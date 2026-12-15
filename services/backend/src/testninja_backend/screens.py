"""Screen sizes a run tests on, and reading them from what someone wrote.

A run may test the same criteria on several screens (desktop, then tablet, then phone). Each
criterion is then checked once per screen, and each check is its own result row.
"""

from __future__ import annotations

import re

ORDER = ("desktop", "tablet", "phone")
_WORDS = {
    "phone": re.compile(r"\b(phones?|mobiles?|iphones?|android phones?|small screens?)\b"),
    "tablet": re.compile(r"\b(tablets?|ipads?)\b"),
    "desktop": re.compile(r"\b(desktops?|laptops?|large screens?|wide screens?)\b"),
}
_EVERY = re.compile(r"\b(all|every|each)\s+(screen|device)s?(\s+sizes?)?\b")


def normalise(screens: list[str] | tuple[str, ...] | None,
              default: str = "desktop") -> list[str]:
    """Known screens, each once, in testing order; [default] when none are given."""
    out = [s for s in ORDER if s in (screens or ())]
    return out or [default]


def from_text(text: str | None) -> list[str]:
    """Screens named in a request, in testing order ([] when none). "On a phone" asks for the
    phone alone; "on desktop and phone" for both; "on every screen" for all three."""
    low = (text or "").lower()
    if _EVERY.search(low):
        return list(ORDER)
    return [s for s in ORDER if _WORDS[s].search(low)]


def plan(criteria: list[str], screens: list[str]) -> list[tuple[str, str]]:
    """(criterion, screen) for every check, screen by screen."""
    return [(c, s) for s in screens for c in criteria]


def describe(screens: list[str] | None) -> str:
    """" on a phone", " on a tablet and a phone", or "" for desktop alone."""
    screens = normalise(screens)
    if screens == ["desktop"]:
        return ""
    names = [{"desktop": "desktop", "tablet": "a tablet", "phone": "a phone"}[s]
             for s in screens]
    return " on " + (names[0] if len(names) == 1
                     else ", ".join(names[:-1]) + " and " + names[-1])
