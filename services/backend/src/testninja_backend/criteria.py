"""Read acceptance criteria, the preview address and other test hints from a Jira description.

Jira Cloud stores descriptions as ADF (Atlassian Document Format), a JSON tree. We flatten it
into blocks (headings, paragraphs, list items), then look, in order, for:

1. A heading or label line like "Acceptance criteria" (or "AC", "Definition of done") and the
   list items or Given/When/Then lines under it, up to the next heading.
2. Given/When/Then scenarios anywhere in the description.
3. As a last resort, every list item in the description, marked as a guess so the reviewer
   confirms it before the first run.

"Out of scope" and "Not tested" sections become the run's not-tested list, "What to test"
sections are read as criteria too, and a line mentioning "preview" gives the preview address.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

AC_HEADING = re.compile(
    r"^\s*(acceptance\s+criteria|acceptance\s+criterion|a\.?\s?c\.?|definition\s+of\s+done|"
    r"what\s+to\s+test|test\s+(cases|steps|plan))\s*:?\s*$", re.I)
OUT_OF_SCOPE_HEADING = re.compile(r"^\s*(out\s+of\s+scope|not\s+tested|non[- ]goals?)\s*:?\s*$", re.I)
GWT_START = re.compile(r"^\s*(scenario\b.*|given\b)", re.I)
GWT_LINE = re.compile(r"^\s*(scenario|given|when|then|and|but)\b", re.I)
TEXT_LIST_ITEM = re.compile(r"^\s*(?:[-*•]|\d+[.)]|\[[ xX]?\])\s+(.*\S)\s*$")
URL = re.compile(r"https?://[^\s<>()\"']+")
LOOM = re.compile(r"https?://(?:www\.)?loom\.com/(?:share|embed)/[0-9a-f]{20,}", re.I)
# A check a person does, not the browser: "[by hand] The confirmation email arrives".
BY_HAND = re.compile(r"^\s*(?:\[\s*(?:by\s+hand|manual|manually)\s*\]|\(\s*(?:by\s+hand|manual|"
                     r"manually)\s*\))\s*[:\-–]?\s*", re.I)


def by_hand(text: str) -> tuple[str, bool]:
    """A criterion without its "[by hand]" mark, and whether it had one."""
    m = BY_HAND.match(text or "")
    return ((text[m.end():].strip(), True) if m and text[m.end():].strip() else (text, False))


def norm_criterion(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


@dataclass
class Block:
    kind: str            # heading, paragraph, item
    text: str
    links: list[str] = field(default_factory=list)
    depth: int = 0       # list nesting depth for items


@dataclass
class ParsedTicket:
    criteria: list[str]
    source: str                      # section, gwt, all_lists, none
    preview_url: str | None
    out_of_scope: list[str]
    loom_links: list[str]
    guessed: bool                    # True when the reviewer should confirm the list
    context: str = ""                # the rest of the description, for the agent
    by_hand: list[str] = field(default_factory=list)   # criteria a person checks

    def to_dict(self) -> dict:
        return {"criteria": self.criteria, "source": self.source, "previewUrl": self.preview_url,
                "outOfScope": self.out_of_scope, "loomLinks": self.loom_links,
                "guessed": self.guessed, "context": self.context, "byHand": self.by_hand}


# ---------------------------------------------------------------- ADF flattening

def _inline(nodes: list[dict] | None, links: list[str]) -> str:
    """Text of inline nodes; link targets are collected into `links`."""
    out: list[str] = []
    for node in nodes or []:
        t = node.get("type")
        if t == "text":
            out.append(node.get("text", ""))
            for mark in node.get("marks") or []:
                if mark.get("type") == "link" and mark.get("attrs", {}).get("href"):
                    links.append(mark["attrs"]["href"])
        elif t in ("inlineCard", "blockCard", "embedCard"):
            url = (node.get("attrs") or {}).get("url")
            if url:
                links.append(url)
                out.append(url)
        elif t == "hardBreak":
            out.append("\n")
        elif t == "mention":
            out.append((node.get("attrs") or {}).get("text", "@someone"))
        elif t in ("emoji",):
            out.append((node.get("attrs") or {}).get("text", ""))
        elif t in ("status", "date"):
            out.append((node.get("attrs") or {}).get("text", ""))
        elif node.get("content"):
            out.append(_inline(node["content"], links))
    return "".join(out)


def _blocks(nodes: list[dict] | None, depth: int = 0) -> list[Block]:
    blocks: list[Block] = []
    for node in nodes or []:
        t = node.get("type")
        if t == "heading":
            links: list[str] = []
            blocks.append(Block("heading", _inline(node.get("content"), links).strip(), links))
        elif t == "paragraph":
            links = []
            text = _inline(node.get("content"), links)
            # Plain-text lists typed into a paragraph ("- one\n- two") count as items.
            lines = [ln for ln in text.split("\n") if ln.strip()]
            if lines and all(TEXT_LIST_ITEM.match(ln) for ln in lines):
                for ln in lines:
                    blocks.append(Block("item", TEXT_LIST_ITEM.match(ln).group(1),
                                        [u for u in links if u in ln], depth))
            else:
                for ln in lines or [""]:
                    blocks.append(Block("paragraph", ln.strip(), [u for u in links if u in ln]
                                        or (links if len(lines) <= 1 else []), depth))
        elif t in ("bulletList", "orderedList", "taskList"):
            for item in node.get("content") or []:
                blocks.extend(_list_item(item, depth))
        elif t in ("blockCard", "embedCard"):
            url = (node.get("attrs") or {}).get("url")
            if url:
                blocks.append(Block("paragraph", url, [url], depth))
        elif t in ("panel", "expand", "nestedExpand", "blockquote", "layoutSection",
                   "layoutColumn", "table", "tableRow", "tableCell", "tableHeader"):
            if t in ("expand", "nestedExpand") and (node.get("attrs") or {}).get("title"):
                blocks.append(Block("heading", node["attrs"]["title"].strip()))
            blocks.extend(_blocks(node.get("content"), depth))
        elif t == "codeBlock":
            links = []
            for ln in _inline(node.get("content"), links).split("\n"):
                if ln.strip():
                    blocks.append(Block("paragraph", ln.strip(), [], depth))
    return blocks


def _list_item(item: dict, depth: int) -> list[Block]:
    """One list item (listItem or taskItem). Nested lists become deeper items."""
    links: list[str] = []
    own: list[str] = []
    nested: list[Block] = []
    if item.get("type") == "taskItem":
        # taskItem holds inline content directly, and may hold nested taskLists.
        inline_nodes = [n for n in item.get("content") or [] if n.get("type") != "taskList"]
        own.append(_inline(inline_nodes, links))
        for sub in item.get("content") or []:
            if sub.get("type") == "taskList":
                for sub_item in sub.get("content") or []:
                    nested.extend(_list_item(sub_item, depth + 1))
    else:
        for child in item.get("content") or []:
            if child.get("type") in ("bulletList", "orderedList", "taskList"):
                for sub_item in child.get("content") or []:
                    nested.extend(_list_item(sub_item, depth + 1))
            else:
                own.append(_inline(child.get("content"), links))
    text = " ".join(s.strip() for s in own if s.strip())
    return [Block("item", text, links, depth), *nested]


def flatten(description) -> list[Block]:
    """ADF document (dict), plain text (str) or None, as a list of blocks."""
    if not description:
        return []
    if isinstance(description, str):
        doc = {"content": [{"type": "paragraph", "content": [{"type": "text", "text": line}]}
                           for line in description.splitlines()]}
        blocks = _blocks(doc["content"])
        for b in blocks:  # plain text keeps URLs only as text
            b.links = URL.findall(b.text)
        return blocks
    return _blocks(description.get("content"))


# ---------------------------------------------------------------- reading

def _is_label(block: Block, pattern: re.Pattern) -> bool:
    """A heading, or a short paragraph used as a heading ("Acceptance criteria:")."""
    if block.kind == "heading":
        return bool(pattern.match(block.text))
    return block.kind == "paragraph" and len(block.text) < 60 and bool(pattern.match(block.text))


def _section(blocks: list[Block], start: int) -> list[Block]:
    """Blocks after a label, up to the next heading or label-like line."""
    out: list[Block] = []
    for b in blocks[start + 1:]:
        if b.kind == "heading" or _is_label(b, AC_HEADING) or _is_label(b, OUT_OF_SCOPE_HEADING):
            break
        out.append(b)
    return out


def _items_with_children(section: list[Block]) -> list[str]:
    """Top-level list items, each with its nested points appended in brackets."""
    items = [b for b in section if b.kind == "item" and b.text]
    if not items:
        return []
    top = min(b.depth for b in items)
    out: list[str] = []
    for b in items:
        if b.depth == top:
            out.append(b.text)
        elif out:
            out[-1] = f"{out[-1]} ({b.text})" if not out[-1].endswith(")") else \
                f"{out[-1][:-1]}; {b.text})"
    return out


def _gwt(lines: list[str]) -> list[str]:
    """Group Given/When/Then lines into one criterion per scenario."""
    scenarios: list[list[str]] = []
    for ln in lines:
        if not GWT_LINE.match(ln):
            continue
        if GWT_START.match(ln) and (not scenarios or any(
                re.match(r"^\s*(when|then)\b", s, re.I) for s in scenarios[-1])):
            scenarios.append([ln.strip()])
        elif scenarios:
            scenarios[-1].append(ln.strip())
        else:
            scenarios.append([ln.strip()])
    out = []
    for sc in scenarios:
        body = [s for s in sc if not re.match(r"^\s*scenario\b", s, re.I)]
        if any(re.match(r"^\s*then\b", s, re.I) for s in body):
            out.append(" ".join(body))
    return out


def _preview_url(blocks: list[Block]) -> str | None:
    for b in blocks:
        if re.search(r"\bpreview\b", b.text, re.I) and b.links:
            return b.links[0]
        if re.search(r"\bpreview\b", b.text, re.I):
            m = URL.search(b.text)
            if m:
                return m.group(0)
    return None


def parse_description(description) -> ParsedTicket:
    blocks = flatten(description)
    criteria: list[str] = []
    source = "none"
    out_of_scope: list[str] = []

    for i, b in enumerate(blocks):
        if _is_label(b, AC_HEADING):
            section = _section(blocks, i)
            found = _items_with_children(section) or _gwt([s.text for s in section])
            criteria.extend(c for c in found if c not in criteria)
            if found:
                source = "section"
        elif _is_label(b, OUT_OF_SCOPE_HEADING):
            section = _section(blocks, i)
            out_of_scope.extend(_items_with_children(section)
                                or [s.text for s in section if s.text])

    if not criteria:
        criteria = _gwt([b.text for b in blocks])
        if criteria:
            source = "gwt"
    guessed = False
    if not criteria:
        criteria = _items_with_children(blocks)
        if criteria:
            source, guessed = "all_lists", True

    # Everything outside the criteria and out-of-scope sections, as context for the agent.
    skip: set[int] = set()
    for i, b in enumerate(blocks):
        if _is_label(b, AC_HEADING) or _is_label(b, OUT_OF_SCOPE_HEADING):
            skip.add(i)
            skip.update(range(i + 1, i + 1 + len(_section(blocks, i))))
    if source in ("gwt", "all_lists"):
        skip.update(i for i, b in enumerate(blocks) if b.text in criteria)
    context = "\n".join(("## " if b.kind == "heading" else "- " if b.kind == "item" else "")
                        + b.text for i, b in enumerate(blocks) if i not in skip and b.text)[:2000]

    marked: list[str] = []
    for i, c in enumerate(criteria):
        text, hand = by_hand(c)
        criteria[i] = text
        if hand:
            marked.append(text)
    all_links = [u for b in blocks for u in b.links] + [m for b in blocks for m in URL.findall(b.text)]
    looms = list(dict.fromkeys(u for u in all_links if LOOM.match(u)))
    return ParsedTicket(criteria=criteria, source=source, preview_url=_preview_url(blocks),
                        out_of_scope=out_of_scope, loom_links=looms, guessed=guessed,
                        context=context, by_hand=marked)
