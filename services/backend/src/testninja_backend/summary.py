"""The one summary sentence every surface shows (ticket, pull request, chat, Confluence).

Rules from the spec: "could not verify" never counts as a pass, a run that tested nothing says
so, and the first blocker is named so the reader knows what to fix.
"""

from __future__ import annotations

import re

STATUSES = ("passed", "failed", "could_not_verify", "not_tested", "overridden")
WAITING_PREFIX = "Waiting for a person"


def _plural(n: int, word: str) -> str:
    plural = {"criterion": "criteria"}.get(word, word + "s")
    return f"{n} {word}" if n == 1 else f"{n} {plural}"


def noun(results: list[dict]) -> str:
    """What one result row is: a criterion, or one criterion on one screen ("check") when a
    run covered several screens."""
    return "check" if len({r.get("screen") for r in results if r.get("screen")}) > 1 \
        else "criterion"


def counts(results: list[dict]) -> dict[str, int]:
    c = {s: 0 for s in (*STATUSES, "pending")}
    for r in results:
        c[r.get("status", "pending")] = c.get(r.get("status", "pending"), 0) + 1
    return c


def summary_sentence(results: list[dict], state: str = "finished") -> str:
    c = counts(results)
    total = len(results)
    unit = noun(results)
    if state in ("queued",):
        return f"Queued: {_plural(total, unit)} to test."
    if state == "running":
        done = total - c["pending"]
        return f"Testing: {done} of {_plural(total, unit)} done so far."
    if state == "cancelled":
        return "Run cancelled."
    if state == "error":
        return "The run could not finish."
    tested = c["passed"] + c["failed"] + c["overridden"]
    # Checks a person does by hand and has not done yet (personchecks.py).
    waiting = sum(1 for r in results if r.get("status") == "could_not_verify"
                  and (r.get("blocker") or "").startswith(WAITING_PREFIX))
    if waiting:
        c["could_not_verify"] -= waiting
        results = [r for r in results if not (r.get("status") == "could_not_verify" and
                                              (r.get("blocker") or "").startswith(WAITING_PREFIX))
                   ] + [r for r in results if r.get("status") == "could_not_verify" and
                        (r.get("blocker") or "").startswith(WAITING_PREFIX)]
    person = f"{waiting} waiting for a person to check by hand" if waiting else ""
    if total == 0 or tested == 0 and c["could_not_verify"] == 0 and not waiting:
        return "Nothing tested."
    if tested == 0 and not c["could_not_verify"]:
        return person[0].upper() + person[1:] + "."
    if tested == 0:
        blocker = next((r.get("blocker") or r.get("observed") for r in results
                        if r.get("status") == "could_not_verify"), None)
        tail = f" ({_short(blocker)})" if blocker else ""
        return f"Nothing could be verified{tail}" + (f", {person}." if person else ".")
    parts = [f"{c['passed']} of {_plural(total, unit)} passed"]
    if c["overridden"]:
        parts.append(f"{c['overridden']} accepted by a reviewer")
    if c["failed"]:
        parts.append(f"{c['failed']} failed")
    if c["could_not_verify"]:
        blocker = next((r.get("blocker") or r.get("observed") for r in results
                        if r.get("status") == "could_not_verify"), None)
        tail = f" ({_short(blocker)})" if blocker else ""
        parts.append(f"{c['could_not_verify']} could not be verified{tail}")
    if c["not_tested"]:
        parts.append(f"{c['not_tested']} not tested")
    if person:
        parts.append(person)
    return ", ".join(parts) + "."


def status_line(results: list[dict], state: str = "finished") -> str:
    """Short line for the collapsed view: "5 of 6 passed" or "Testing 2/6"."""
    c = counts(results)
    total = len(results)
    if state == "running":
        return f"Testing {total - c['pending']}/{total}"
    if state == "queued":
        return "Queued"
    if state in ("cancelled", "error"):
        return {"cancelled": "Cancelled", "error": "Run failed"}[state]
    if c["failed"]:
        return f"{c['failed']} failed, {c['passed']} of {total} passed"
    if c["could_not_verify"]:
        return f"{c['passed']} of {total} passed, {c['could_not_verify']} unverified"
    return f"{c['passed'] + c['overridden']} of {total} passed"


def _short(text: str, limit: int = 70) -> str:
    """First sentence of a blocker, without Markdown, short enough for one line."""
    text = re.sub(r"[`*_]|^\s*[-*•]\s+", "", text, flags=re.M)
    text = " ".join(text.split())
    first = text.split(". ")[0].rstrip(".")
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"
