"""Failure analysis helpers and the quality report's figures, without a database."""

import uuid
from datetime import UTC, datetime, timedelta

from testninja_backend.analysis import cause_line, events_for, hunks, snippet, trend
from testninja_backend.pagechecks import summarise
from testninja_backend.quality import compute

DIFF = """diff --git a/src/App.jsx b/src/App.jsx
index 1..2 100644
--- a/src/App.jsx
+++ b/src/App.jsx
@@ -10,6 +10,7 @@ export default function App() {
   const [query, setQuery] = useState('');
-  const shown = tasks.filter((t) => t.title.toLowerCase().includes(query.toLowerCase()));
+  const shown = tasks.filter((t) => t.title.includes(query));
+  // case-sensitive on purpose?
   return (
     <main>
       <Search value={query} onChange={setQuery} />
"""


def test_snippet_from_the_diff():
    files = hunks(DIFF)
    assert "src/App.jsx" in files
    cut = snippet(DIFF, "App.jsx", 11)
    assert cut["file"] == "src/App.jsx"
    focus = [line for line in cut["lines"] if line["focus"]][0]
    assert focus["n"] == 11 and focus["mark"] == "added" and "includes(query)" in focus["text"]
    assert any(line["mark"] == "removed" for line in cut["lines"])
    assert snippet(DIFF, "other.js", 3) is None


def test_events_are_real_and_ordered():
    steps = [{"at": 1.0, "kind": "action", "text": "Type \"MILK\" into Search", "url": None,
              "ok": None},
             {"at": 0.5, "kind": "say", "text": "The list shows 3 tasks before searching",
              "url": None, "ok": None},
             {"at": 0.6, "kind": "say", "text": "Let me take a snapshot first", "url": None,
              "ok": None},
             {"at": 2.0, "kind": "result", "text": "Failed", "url": None, "ok": False}]
    console = [{"position": 2, "level": "error", "at": 1.4, "text": "TypeError: x is undefined"},
               {"position": 3, "level": "error", "at": 9, "text": "other criterion"}]
    network = [{"position": 2, "at": 1.2, "method": "GET", "url": "https://a/api/tasks",
                "status": 500, "resBody": "boom"},
               {"position": 2, "at": 1.1, "method": "GET", "url": "https://a/app.js",
                "status": 200}]
    result = {"status": "failed", "judged_at_s": 2.0, "observed": "No tasks shown",
              "blocker": None}
    ev = events_for(2, steps, console, network, None, result)
    # The tester's note stays, its plan and the duplicate verdict go.
    assert [e["kind"] for e in ev] == ["note", "action", "request", "console", "result"]
    assert [e["id"] for e in ev] == ["E1", "E2", "E3", "E4", "E5"]
    assert "answered 500" in ev[2]["title"]
    assert ev[-1]["title"] == "Check failed" and ev[-1]["detail"] == "No tasks shown"


def test_trend_and_cause_line():
    t = trend(["passed", "failed", "passed"], "failed")
    assert t["results"] == ["passed", "failed", "passed", "failed"]
    assert t["failed"] == 2 and t["flips"] == 3
    line = cause_line({"categoryLabel": "App bug",
                       "explanation": "Search compares titles case-sensitively. More text."})
    assert line == "Likely cause (App bug): Search compares titles case-sensitively."


def _run(key, days_ago, commit="c1", trigger="pr"):
    return {"id": uuid.uuid4(), "issue_key": key,
            "created_at": datetime.now(UTC) - timedelta(days=days_ago, hours=1),
            "trigger": trigger, "commit_sha": commit, "pull_request": 1, "suite_id": None,
            "screens": ["desktop"], "viewport": "desktop", "suite_name": None}


def test_quality_figures():
    runs = [_run("KAN-2", 20), _run("KAN-2", 3, "c2"), _run("KAN-2", 2, "c2"),
            _run("KAN-3", 1, "c3")]
    res = []
    # KAN-2 search: passed 20 days ago (previous period), then failed, passed on the same
    # commit (flaky) - and "Add" always passes.
    for r, status in zip(runs[:3], ["passed", "failed", "passed"], strict=True):
        res.append({"run_id": r["id"], "position": 1, "criterion": "Search ignores case",
                    "status": status, "screen": "desktop", "attempts": 1, "main_status": None})
        res.append({"run_id": r["id"], "position": 2, "criterion": "Add a task",
                    "status": "passed", "screen": "desktop", "attempts": 1, "main_status": None})
    res.append({"run_id": runs[3]["id"], "position": 1, "criterion": "Archive", "status": "failed",
                "screen": "phone", "attempts": 2, "main_status": "passed"})
    analyses = [{"run_id": runs[1]["id"], "position": 1, "category": "app_bug",
                 "error_type": "Wrong text"},
                {"run_id": runs[3]["id"], "position": 1, "category": "environment",
                 "error_type": "Feature flag"}]
    a11y = {"rules": [{"id": "button-name", "impact": "critical", "help": "Buttons need text",
                       "elements": 2, "newElements": 1, "wcag": ["4.1.2"], "nodes": []}],
            "passes": 18, "newElements": 1, "standard": "WCAG 2.2 AA"}
    pages = [{"run_id": runs[3]["id"], "path": "/", "screen": "desktop", "url": "https://x/",
              "visual_state": "changed", "review": None, "a11y": a11y,
              "triage": {"changes": [{"n": 1, "what": "New icon button", "expected": False}]}}]
    now = datetime.now(UTC)
    data = {"now": now, "since": now - timedelta(days=14), "before": now - timedelta(days=28),
            "runs": runs, "results": res, "analyses": analyses, "pages": pages,
            "vitals": [{"run_id": runs[3]["id"], "vitals": [{"url": "https://x/", "lcp": 3900}]}]}
    out = compute(data, 14)
    tiles = out["tiles"]
    assert tiles["runs"] == {"value": 3, "previous": 1}
    assert tiles["passRate"]["value"] == 60           # 3 of 5 checks in the period
    assert tiles["newFailures"]["value"] == 1          # search failed after passing before
    assert tiles["flaky"]["value"] == 1                # failed and passed on commit c2
    assert tiles["a11y"]["value"] == 2 and tiles["a11y"]["new"] == 1
    assert tiles["visual"] == {"value": 1, "unexplained": 1, "previous": 0}
    assert out["topFailing"][0]["criterion"] in ("Search ignores case", "Archive")
    assert {c["category"]: c["count"] for c in out["categories"]}["environment"] == 1
    assert out["slowPages"][0]["lcp"] == 3900
    assert len(out["days"]) == 15 and len(out["runHistory"]) == 3


def test_page_summary():
    pages = [{"path": "/", "screen": "desktop", "visual_state": "changed", "review": None,
              "triage": {"changes": [{"n": 1, "expected": False}, {"n": 2, "expected": True}]},
              "a11y": {"rules": [{"id": "x", "impact": "serious", "elements": 3,
                                  "newElements": 2, "nodes": [{"target": "a"}]}],
                       "passes": 9, "newElements": 2, "before": {"elements": 1}}},
             {"path": "/s", "screen": "desktop", "visual_state": "same", "review": None,
              "triage": None, "a11y": {"rules": [], "passes": 10, "newElements": 0}}]
    s = summarise(pages, "main")
    assert s["visual"] == {"pages": 2, "compared": 2, "changed": 1, "unexplained": 1,
                           "unreviewed": 0, "accepted": 0,
                           "reviewed": 0, "rejected": 0}
    assert s["a11y"]["issues"] == 3 and s["a11y"]["new"] == 2 and s["a11y"]["score"] == 95
