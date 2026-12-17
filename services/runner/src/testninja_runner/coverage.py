"""What the tester saw and used on each page, for the coverage map.

Every snapshot the tester takes lists the page's controls (agent-browser `snapshot -i -u`): buttons,
links with their addresses, fields, boxes, dropdowns. Every action on a control is noted with what
it did to it: a click, a field filled or left empty when the form was sent, a box turned on or
off, a value picked. The run hands the pages over with its evidence; the backend (coverage.py
there) merges them per screen of the app and works out what the team's tests cover.

Nothing here talks to the model or the network: it only reads what the tester already does.
"""

from __future__ import annotations

import re
from urllib.parse import urlparse

# One line of an agent-browser snapshot: indent, role, optional "name", optional [attributes],
# optional ": value" (a field's text, a dropdown's choice, "No file chosen").
LINE = re.compile(r'^(?P<indent>\s*)-\s*(?P<role>[A-Za-z][\w-]*)'
                  r'(?:\s+"(?P<name>(?:[^"\\]|\\.)*)")?'
                  r'(?:\s*\[(?P<attrs>[^\]]*)\])?'
                  r'(?::\s*(?P<value>.*))?$')
ATTR = re.compile(r'(\w[\w-]*)(?:=("[^"]*"|[^,\]]*))?')

# The kinds of control the map measures, by accessibility role.
KIND = {
    "button": "action", "link": "action", "menuitem": "action", "tab": "action",
    "treeitem": "action", "radio": "action", "menuitemradio": "action",
    "textbox": "field", "searchbox": "field", "spinbutton": "field",
    "checkbox": "toggle", "switch": "toggle", "menuitemcheckbox": "toggle",
    "combobox": "choice", "listbox": "choice",
    "slider": "slider",
}
# Buttons that send what was typed: pressing one with a field still empty counts as
# "left empty" for that field.
SUBMIT = re.compile(r"\b(save|submit|add|create|send|sign ?in|log ?in|sign ?up|register|continue|"
                    r"next|search|apply|update|confirm|ok|done|post|pay|checkout|place order|"
                    r"subscribe|join|book|reserve|go)\b", re.I)
NO_FILE = re.compile(r"no files? (chosen|selected)", re.I)
# Controls the hosting adds to previews, not the app's own.
INJECTED = re.compile(r"^(vercel toolbar|open vercel toolbar|netlify drawer|open next\.js dev tools|"
                      r"open tanstack query devtools|react query devtools|toggle devtools)$", re.I)
MAX_PAGES = 60
MAX_CONTROLS = 150
MAX_LINKS = 80


def clean_name(name: str | None) -> str:
    return " ".join((name or "").replace('\\"', '"').split())[:120]


def control_key(role: str, name: str) -> str:
    """The same control across runs: role and name, numbers ignored ("3 items left" and
    "4 items left" are one), case and spacing ignored."""
    return f"{role}|{re.sub(r'[0-9]+', '#', name.lower())[:80]}"


def parse(tree: str) -> list[dict]:
    """The elements of a snapshot, with their parent element's ref (options under a dropdown)."""
    out: list[dict] = []
    stack: list[tuple[int, dict]] = []
    for line in (tree or "").splitlines():
        m = LINE.match(line)
        if not m:
            continue
        attrs: dict[str, str] = {}
        for k, v in ATTR.findall(m.group("attrs") or ""):
            attrs[k] = (v or "true").strip().strip('"')
        el = {"role": m.group("role"), "name": clean_name(m.group("name")),
              "ref": attrs.get("ref"), "attrs": attrs,
              "value": (m.group("value") or "").strip()[:200]}
        depth = len(m.group("indent"))
        while stack and stack[-1][0] >= depth:
            stack.pop()
        el["parent"] = stack[-1][1] if stack else None
        stack.append((depth, el))
        out.append(el)
    return out


LOGIN_PATH = re.compile(r"log-?in|sign-?in|sign-?on|sign-?up|auth|session|register", re.I)
PASSWORD_NAME = re.compile(r"\b(password|passcode|passwort|mot de passe|contrase(n|ñ)a)\b", re.I)
SIGN_IN_NAME = re.compile(r"\b(sign in|log in|login|sign on|continue|next|submit)\b", re.I)


def signin_wall(tree: str, path: str | None = None) -> bool:
    """The page shows a sign-in form where the app's own screen will be once signed in: a
    password field and a sign-in button, on an address that is not a sign-in page itself."""
    if path and LOGIN_PATH.search(path):
        return False
    els = parse(tree)
    return (any(e["role"] == "textbox" and PASSWORD_NAME.search(e["name"] or "") for e in els)
            and any(e["role"] in ("button", "link") and SIGN_IN_NAME.search(e["name"] or "")
                    for e in els))


def kind_of(el: dict, page_host: str | None) -> str | None:
    role = el["role"]
    if role == "option":
        return None                      # a value of its dropdown, not a control of its own
    if role == "button" and NO_FILE.search(el["value"] or ""):
        return "upload"
    kind = KIND.get(role)
    if INJECTED.match(el["name"] or ""):
        return None
    if role == "listbox" and not el["name"]:
        return None                      # an open dropdown's popup (Firefox), not a control
    if kind == "action" and role == "link":
        url = el["attrs"].get("url") or ""
        host = urlparse(url).hostname if "://" in url else None
        if url.startswith(("mailto:", "tel:", "javascript:")):
            return "external"
        if host and page_host and host != page_host:
            return "external"
    return kind


def row_templates(els: list[dict]) -> dict[str, str]:
    """Controls repeated once per row ("Delete Buy milk", "Delete Walk dog", "Delete Read") are
    one control: name -> "Delete …". Links need more repeats (navigation shares words)."""
    groups: dict[tuple[str, str], list[str]] = {}
    for el in els:
        words = el["name"].split()
        if len(words) >= 2:
            groups.setdefault((el["role"], words[0].lower()), []).append(el["name"])
    out = {}
    for (role, first), names in groups.items():
        distinct = set(names)
        if len(distinct) >= (5 if role == "link" else 3):
            word = names[0].split()[0]
            for n in distinct:
                out[f"{role}|{n}"] = f"{word} …"
    return out


class PageLog:
    """The pages one run's testers saw, their controls, and what they did with them."""

    def __init__(self) -> None:
        self.pages: dict[str, dict] = {}
        self.order: list[str] = []            # refs in page order, from the latest snapshot
        self.url: str | None = None
        self.refs: dict[str, dict] = {}       # @e3 -> {key, kind, el} from the latest snapshot
        self.filled: set[str] = set()         # fields filled since the page was opened
        self.screen: str | None = None
        # The control used last (its name), and the move the latest snapshot showed: the page
        # the tester came from and how, when it landed on a different page.
        self.last_via: str | None = None
        self.last_move: dict | None = None

    # ---------------------------------------------------------------- reading the page

    def _page(self, url: str) -> dict | None:
        url = page_url(url)
        if not url:
            return None
        page = self.pages.get(url)
        if page is None:
            if len(self.pages) >= MAX_PAGES:
                return None
            page = {"url": url, "heading": None, "controls": {}, "used": {}, "links": [],
                    "reached": [], "checks": [], "screens": []}
            self.pages[url] = page
        return page

    def on_snapshot(self, url: str, tree: str, *, position: int | None = None,
                    screen: str | None = None) -> None:
        url = (url or "").strip().splitlines()[-1].strip() if (url or "").strip() else ""
        if not url.startswith(("http://", "https://")):
            return
        self.last_move = None
        if page_url(url) != page_url(self.url or ""):
            self.filled = set()
            if self.url:
                self.last_move = {"from": page_url(self.url), "via": self.last_via or ""}
            self.last_via = None
        self.url = url
        page = self._page(url)
        if page is not None and self.last_move and len(page.setdefault("entered", [])) < 12:
            page["entered"].append(self.last_move)
        if page is None:
            self.refs = {}
            return
        host = urlparse(url).hostname
        els = parse(tree)
        rows = row_templates([e for e in els if KIND.get(e["role"]) in ("action", "toggle")])
        self.refs = {}
        self.order = []
        # The page's name as it looks now: its main heading, else its first heading (a sign-in
        # form first, the app after signing in: the latest wins).
        # A sign-in form shown later at the same address (after signing out) does not rename it.
        heads = [e for e in els if e["role"] == "heading" and e["name"]]
        main = next((e for e in heads if e["attrs"].get("level") == "1"), heads[0] if heads else None)
        wall = signin_wall(tree, urlparse(url).path)
        if main and not (page.get("heading") and wall):
            page["heading"] = main["name"][:120]
            page["wall"] = wall
        for el in els:
            kind = kind_of(el, host)
            if el["role"] == "link" and el["attrs"].get("url"):
                link = el["attrs"]["url"]
                if kind != "external" and link not in page["links"] \
                        and len(page["links"]) < MAX_LINKS:
                    page["links"].append(link)
            if not kind or not el["name"] and kind not in ("field", "choice", "toggle", "slider"):
                if el.get("ref") and el["role"] == "option":
                    self.refs[f"@{el['ref']}"] = {"option": el}
                continue
            name = rows.get(f"{el['role']}|{el['name']}") or el["name"] or el["role"]
            key = control_key(el["role"], name)
            if key not in page["controls"] and len(page["controls"]) < MAX_CONTROLS:
                page["controls"][key] = {"role": el["role"], "name": name, "kind": kind,
                                         **({"row": True} if name.endswith("…") else {})}
            if el.get("ref"):
                self.refs[f"@{el['ref']}"] = {"key": key, "kind": kind, "el": el}
                self.order.append(f"@{el['ref']}")
        if position is not None and position not in page["reached"]:
            page["reached"].append(position)
        if screen and screen not in page["screens"]:
            page["screens"].append(screen)

    # ---------------------------------------------------------------- what the tester did

    def _use(self, key: str, what: str, position: int | None) -> None:
        page = self._page(self.url or "")
        if page is None or key not in page["controls"]:
            return
        used = page["used"].setdefault(key, {"i": [], "p": []})
        if what not in used["i"] and len(used["i"]) < 12:
            used["i"].append(what)
        if position is not None and position not in used["p"]:
            used["p"].append(position)

    def _ref(self, ref: str) -> dict | None:
        ref = ref if ref.startswith("@") else (f"@{ref}" if re.fullmatch(r"e\d+", ref) else ref)
        return self.refs.get(ref)

    def _form_fields(self, ref: str | None) -> list[dict]:
        """The fields sent with a button: those just before it in the page, back to the
        previous button or link (a snapshot has no form boundaries). Search boxes stand alone."""
        order = getattr(self, "order", [])
        if ref not in order:
            return []
        out = []
        for r in reversed(order[:order.index(ref)]):
            info = self.refs.get(r) or {}
            if info.get("kind") == "action" and info["el"]["role"] in ("button", "link", "tab",
                                                                         "menuitem", "treeitem"):
                break                      # radios and checkboxes belong to the form
            if info.get("kind") == "field" and info["el"]["role"] != "searchbox":
                out.append(info)
        return out

    def _left_empty(self, position: int | None, ref: str | None = None) -> None:
        """A form was sent: its fields the tester did not fill were left empty."""
        for info in self._form_fields(ref):
            if info["key"] not in self.filled and not (info["el"].get("value") or "").strip():
                self._use(info["key"], "empty", position)

    def on_action(self, command: list[str], position: int | None) -> None:
        if not command or not self.url:
            return
        verb, args = command[0], command[1:]
        if verb in ("open", "back", "forward", "reload", "goto", "navigate"):
            self.last_via = None          # an address typed or history: no control led there
            return
        if verb == "press" and args and args[0].lower() == "enter":
            return                        # which form the focus was in is not known
        if verb not in ("click", "dblclick", "fill", "select", "drag", "hover") or not args:
            return
        info = self._ref(args[0])
        if not info:
            return
        if "option" in info:                      # an option clicked in an open dropdown
            parent = info["option"].get("parent")
            if parent and parent.get("ref"):
                owner = self._ref(parent["ref"])
                if owner and owner.get("kind") == "choice":
                    self._use(owner["key"], f"pick:{info['option']['name'][:60]}", position)
            return
        key, kind, el = info["key"], info["kind"], info["el"]
        if verb in ("click", "dblclick") and kind == "action":
            self.last_via = (el.get("name") or "")[:80] or None
        if verb == "fill":
            text = args[1] if len(args) > 1 else ""
            if kind in ("field", "choice"):
                self._use(key, "filled" if text.strip() else "empty", position)
                if text.strip():
                    self.filled.add(key)
            return
        if verb == "select":
            if kind == "choice":
                self._use(key, f"pick:{(args[1] if len(args) > 1 else '')[:60]}", position)
            return
        if verb == "drag":
            if kind == "slider":
                self._use(key, "change", position)
            return
        if verb == "hover":
            self._use(key, "hover", position)
            return
        # click or double-click
        if kind == "toggle":
            state = el["attrs"].get("checked", "false")
            self._use(key, "off" if state == "true" else "on", position)
            # The tester rarely snapshots between two clicks on the same box: flip it here.
            el["attrs"]["checked"] = "false" if state == "true" else "true"
        elif kind == "action":
            self._use(key, "click", position)
            if el["role"] == "button" and SUBMIT.search(el["name"] or ""):
                ref = args[0] if args[0].startswith("@") else f"@{args[0]}"
                self._left_empty(position, ref)
        elif kind in ("field", "choice", "slider", "upload"):
            self._use(key, "focus", position)

    def on_result(self, position: int) -> None:
        page = self._page(self.url or "")
        if page is not None and position not in page["checks"]:
            page["checks"].append(position)

    def export(self) -> list[dict]:
        return [p for p in self.pages.values() if p["controls"] or p["checks"]]


def page_url(url: str) -> str:
    """A page's address without its query and plain anchors; hash routes (#/settings) stay."""
    if not url or "://" not in url:
        return ""
    u = urlparse(url)
    frag = u.fragment if u.fragment.startswith(("/", "!/")) else ""
    return f"{u.scheme}://{u.netloc}{u.path or '/'}" + (f"#{frag}" if frag else "")


# A path segment that is an id, not a screen (the backend's coverage.py has the same rule).
ID_SEGMENT = re.compile(r"^(\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
                        r"|[0-9a-f]{12,}|(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{16,}"
                        r"|\[[^\]]+\]|\{[^}]+\}|:[A-Za-z_]\w*)$", re.I)


def screen_path(url: str | None) -> str | None:
    """A screen of the app as the map names it: the address's path with ids as :id, a hash
    route (#/settings) kept."""
    if not url or "://" not in url:
        return None
    u = urlparse(url)

    def segs(p: str) -> list[str]:
        return [":id" if ID_SEGMENT.match(s) else s for s in p.split("/") if s]
    out = "/" + "/".join(segs(u.path or "/"))
    frag = u.fragment.lstrip("!") if u.fragment.startswith(("/", "!/")) else ""
    if frag:
        out = (out if out != "/" else "") + "#/" + "/".join(segs(frag))
    return out[:300]
