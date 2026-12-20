"""Reading what someone asks TestNinja for in a comment, a mention or an automation prompt.

"re-test criterion 3 on a phone-sized screen" is a run of criterion 3 on a phone;
"criteria 2 and 4, and try a very long title" is a run of criteria 2 and 4 with an instruction
for the tester; "what failed?" asks for the latest results without testing again.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import screens as screen_sizes

_NUMBERS = re.compile(
    r"\b(?:criteri(?:on|a)|acceptance\s+criteri(?:on|a)|ac|check|item)s?\s*(?:no\.?\s*|number\s*|#\s*)?"
    r"(\d{1,2}(?:\s*(?:,|and|&|or|-|to)\s*\d{1,2})*)"
    r"|#(\d{1,2})\b", re.I)
_RANGE = re.compile(r"(\d{1,2})\s*(?:-|to)\s*(\d{1,2})")
_FAILED = re.compile(r"\b(the\s+)?(failed|failing|failures?|broken)\b(\s+(ones|criteria|checks))?"
                     r"(?!\s+in\b)", re.I)
_STATUS = re.compile(r"\b(status|results?|what\s+(failed|passed|happened)|did\s+it\s+pass|"
                     r"how\s+did\s+it\s+go|summary|report|"
                     # "why did PAY-88 fail?", "why is the split failing?", "what went wrong"
                     r"why\s+(did|does|do|is|was|are|were|has|have)\b[^?!\n]{0,200}?"
                     r"\b(fail(s|ed|ing)?|break(s|ing)?|broke|broken)|"
                     r"what\s+(went\s+wrong|broke|is\s+broken|is\s+failing))\b", re.I)
_RUN = re.compile(r"\b(re-?test|re-?run|test|run|check|verify|try|again|go)\b", re.I)
_HELP = re.compile(r"^\s*(help|\?|what can you do)\s*[?.!]*\s*$", re.I)
_MENTION = re.compile(r"(^|\s)@[\w.\-]+(\s+[A-Z][\w\-]*)?")
_FILLER = re.compile(
    r"\b(please|pls|can|could|would|you|kindly|now|just|the|a|an|on|in|with|using|for|of|"
    r"and|re-?test|re-?run|test|testing|run|check|verify|again|criteri(?:on|a)|screens?|"
    r"sized?|size|viewports?|ninja|testninja|it|this|work|item|thanks|thank)\b", re.I)


@dataclass
class Ask:
    intent: str = "run"                     # run, status or help
    numbers: list[int] = field(default_factory=list)
    screens: list[str] = field(default_factory=list)
    places: list[str] = field(default_factory=list)
    failed_only: bool = False
    steering: str | None = None


def numbers_in(text: str) -> list[int]:
    out: list[int] = []
    for m in _NUMBERS.finditer(text):
        chunk = m.group(1) or m.group(2) or ""
        for a, b in _RANGE.findall(chunk):
            lo, hi = sorted((int(a), int(b)))
            out += list(range(lo, min(hi, lo + 19) + 1))
        chunk = _RANGE.sub(" ", chunk)
        out += [int(n) for n in re.findall(r"\d{1,2}", chunk)]
    return [n for n in dict.fromkeys(out) if n > 0]


def parse_ask(text: str | None) -> Ask:
    """What a comment or prompt asks for. Anything left after the criterion numbers and screen
    sizes is passed to the tester as an instruction."""
    raw = _MENTION.sub(" ", text or "").strip()
    if _HELP.match(raw):
        return Ask(intent="help")
    from .places import from_text as places_in, strip_words as strip_places
    ask = Ask(numbers=numbers_in(raw), screens=screen_sizes.from_text(raw),
              places=places_in(raw))
    ask.failed_only = bool(_FAILED.search(raw)) and bool(_RUN.search(raw))
    if _STATUS.search(raw) and not _RUN.search(_STATUS.sub(" ", raw)):
        ask.intent = "status"
        return ask
    rest = _NUMBERS.sub(" ", raw)
    rest = screen_sizes.strip_words(strip_places(rest.lower()))
    rest = _FAILED.sub(" ", rest)
    left = [w for w in re.findall(r"[\w'’-]+", _FILLER.sub(" ", rest)) if not w.isdigit()]
    if len(left) >= 3:
        ask.steering = " ".join(raw.split())[:2000]
    return ask
