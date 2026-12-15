"""The settings page's 14-day overview: verdicts per day, first-run passes, typical time."""

from datetime import date, datetime, timedelta, timezone

from testninja_backend.overview import summarize

TODAY = date(2026, 12, 15)


def run(day_offset, state="finished", ok=0, failed=0, unverified=0, total=None, key="KAN-1",
        seconds=60):
    created = datetime(2026, 12, 15, 9, tzinfo=timezone.utc) - timedelta(days=day_offset)
    return {"issue_key": key, "created_at": created, "started_at": created,
            "finished_at": created + timedelta(seconds=seconds), "state": state,
            "ok": ok, "failed": failed, "unverified": unverified,
            "total": total if total is not None else ok + failed + unverified}


def test_summarize_counts_verdicts_per_day_and_first_runs():
    rows = [
        run(3, ok=2, failed=1, key="KAN-1", seconds=90),        # first run of KAN-1: needs work
        run(1, ok=3, key="KAN-1", seconds=60),                  # later run: all clear
        run(1, ok=2, key="KAN-2", seconds=120),                 # first run of KAN-2: all clear
        run(0, ok=1, unverified=1, key="KAN-3", seconds=30),    # blocked
        run(0, state="error", key="KAN-4"),          # did not finish
        run(20, ok=1, key="KAN-5"),                             # outside the window (query filters)
    ]
    out = summarize(rows, TODAY)
    assert len(out["days"]) == 14
    assert out["days"][-1]["date"] == "2026-12-15"
    assert out["days"][0]["date"] == "2026-12-02"
    by_date = {d["date"]: d for d in out["days"]}
    assert by_date["2026-12-12"]["needsWork"] == 1
    assert by_date["2026-12-14"]["allClear"] == 2
    assert by_date["2026-12-15"]["blocked"] == 1 and by_date["2026-12-15"]["other"] == 1
    assert out["runs"] == 6
    # First finished run per work item: KAN-1 needs work, KAN-2 all clear, KAN-3 blocked, KAN-5 all clear.
    assert out["workItems"] == 4
    assert out["passedFirstTime"] == 50
    assert out["typicalSeconds"] == 60
    assert "costUsd" not in out


def test_summarize_empty_site():
    out = summarize([], TODAY)
    assert out["runs"] == 0 and out["passedFirstTime"] is None and out["typicalSeconds"] is None
    assert all(sum(v for k, v in d.items() if k != "date") == 0 for d in out["days"])
