"""Screen sizes a run tests on, and reading them from what someone wrote.

A run may test the same criteria on several screens (desktop, then tablet, then phone). Each
criterion is then checked once per screen, and each check is its own result row.
"""

from __future__ import annotations

import re

ORDER = ("desktop", "tablet", "phone", "firefox", "edge", "safari", "android", "ios")
# The preview in a browser: Chrome at three sizes, desktop Firefox and Edge, and Safari on a
# cloud iPhone.
WEB = ("desktop", "tablet", "phone", "firefox", "edge", "safari")
# Web screens that can test from another country (places.py): the browsers in sandboxes.
# Safari runs on a cloud iPhone, from the United States.
PLACED = ("desktop", "tablet", "phone", "firefox", "edge")
BROWSERS = ("firefox", "edge", "safari")
APPS = ("android", "ios")          # the app build on a cloud device, not a browser
_WORDS = {
    "phone": re.compile(r"\b(phones?|mobiles?|iphones?|android phones?|small screens?)\b"),
    "tablet": re.compile(r"\b(tablets?|ipads?)\b"),
    "desktop": re.compile(r"\b(desktops?|laptops?|large screens?|wide screens?)\b"),
}
_EVERY = re.compile(r"\b(all|every|each)\s+(screen|device)s?(\s+sizes?)?\b")
_BROWSER_WORDS = {
    "firefox": re.compile(r"\bfire\s?fox\b"),
    "edge": re.compile(r"\b(ms |microsoft )?edge\b"),
    "safari": re.compile(r"\bsafari\b"),
}
_ALL_BROWSERS = re.compile(r"\b(cross[- ]browser|(all|every|each|other) browsers?)\b")


def normalise(screens: list[str] | tuple[str, ...] | None,
              default: str = "desktop") -> list[str]:
    """Known screens, each once, in testing order; [default] when none are given."""
    out = [s for s in ORDER if s in (screens or ())]
    return out or [default]


_APP_WORDS = {
    "android": re.compile(r"\bandroid\b"),
    "ios": re.compile(r"\b(ios|iphone app|ipad app|iphone simulator)\b"),
}
# "On an iPhone" means the iPhone app only when the work item has app builds; otherwise it is
# a phone-sized browser window.
_IPHONE = re.compile(r"\bon (an |the )?iphones?\b")
_BOTH_APPS = re.compile(r"\b(both platforms|mobile apps?|the app on (both|each)|"
                        r"android and (ios|iphone)|(ios|iphone) and android)\b")


def strip_words(text: str) -> str:
    """The text without the words that name screens or devices (what is left may be an
    instruction for the tester)."""
    for rx in (*_WORDS.values(), *_APP_WORDS.values(), *_BROWSER_WORDS.values(), _BOTH_APPS,
               _IPHONE, _EVERY, _ALL_BROWSERS):
        text = rx.sub(" ", text)
    return text


def from_text(text: str | None, apps: bool = False) -> list[str]:
    """Screens named in a request, in testing order ([] when none). "On a phone" asks for the
    phone alone; "on desktop and phone" for both; "on every screen" for all three. With
    `apps` (the work item has app builds), "on Android", "on iOS" and "on both platforms" ask
    for the app on those devices, and "iPhone" means the app rather than a phone-sized page."""
    low = (text or "").lower()
    found: list[str] = []
    if _BOTH_APPS.search(low):
        found = list(APPS)
    else:
        found = [s for s in APPS if _APP_WORDS[s].search(low)
                 or (s == "ios" and apps and _IPHONE.search(low))]
    if found:
        low = _APP_WORDS["android"].sub(" ", _APP_WORDS["ios"].sub(" ", low))
        if apps:
            low = _IPHONE.sub(" ", low)
    browsers = list(BROWSERS) if _ALL_BROWSERS.search(low) else [
        b for b in BROWSERS if _BROWSER_WORDS[b].search(low)]
    if browsers and _ALL_BROWSERS.search(low) and "desktop" not in browsers:
        browsers = ["desktop", *browsers]          # Chrome too, when every browser is asked for
    if _EVERY.search(low):
        return normalise(["desktop", "tablet", "phone", *browsers, *found])
    sizes = [s for s in ("desktop", "tablet", "phone") if _WORDS[s].search(low)]
    return normalise(sizes + browsers + found) if (sizes or browsers or found) else []


def label(screen: str) -> str:
    """How a screen is named on its own: Desktop, Tablet, Phone, Android, iPhone."""
    return {"desktop": "Desktop", "tablet": "Tablet", "phone": "Phone", "android": "Android",
            "ios": "iPhone", "firefox": "Firefox", "edge": "Edge",
            "safari": "Safari on iPhone"}.get(screen, screen.title())


def plan(criteria: list[str], screens: list[str]) -> list[tuple[str, str]]:
    """(criterion, screen) for every check, screen by screen."""
    return [(c, s) for s in screens for c in criteria]


def describe(screens: list[str] | None) -> str:
    """" on a phone", " on a tablet and a phone", or "" for desktop alone."""
    screens = normalise(screens)
    if screens == ["desktop"]:
        return ""
    names = [{"desktop": "desktop", "tablet": "a tablet", "phone": "a phone",
              "android": "Android", "ios": "iPhone", "firefox": "Firefox", "edge": "Edge",
              "safari": "Safari on iPhone"}[s] for s in screens]
    return " on " + (names[0] if len(names) == 1
                     else ", ".join(names[:-1]) + " and " + names[-1])
