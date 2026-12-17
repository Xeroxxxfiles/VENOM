from datetime import date

import pytest

from venom.cli import main
from venom.core import Tracker, TrackerError

TODAY = date(2026, 12, 16)


@pytest.fixture
def tracker(tmp_path):
    return Tracker(tmp_path / "p.json")


def test_add_assigns_ids_and_fields(tracker):
    a = tracker.add("cs2-matches", "Team A beats Team B", 0.7, "2026-12-20", today=TODAY)
    b = tracker.add("cs2-tournaments", "Team A wins the event", 0.55, "2027-01-31", today=TODAY)
    assert (a.id, b.id) == (1, 2)
    assert a.created == "2026-12-16" and not a.resolved


@pytest.mark.parametrize(
    "kwargs, message",
    [
        (dict(topic="weather"), "unknown topic"),
        (dict(claim="   "), "claim"),
        (dict(confidence=0.3), "confidence"),
        (dict(confidence=1.2), "confidence"),
        (dict(deadline="2026-12-01"), "past"),
        (dict(deadline="soon"), "date"),
    ],
)
def test_add_rejects_bad_input(tracker, kwargs, message):
    args = dict(topic="cs2-matches", claim="x", confidence=0.6, deadline="2026-12-31")
    args.update(kwargs)
    with pytest.raises(TrackerError, match=message):
        tracker.add(**args, today=TODAY)


def test_resolve_and_double_resolve(tracker):
    tracker.add("cs2-matches", "x", 0.6, "2026-12-31", today=TODAY)
    p = tracker.resolve(1, True, note="2-1", today=TODAY)
    assert p.outcome is True and p.resolved_on == "2026-12-16" and p.note == "2-1"
    with pytest.raises(TrackerError, match="already resolved"):
        tracker.resolve(1, False)
    with pytest.raises(TrackerError, match="no prediction"):
        tracker.resolve(99, True)


def test_save_and_reload(tmp_path):
    path = tmp_path / "nested" / "p.json"
    t = Tracker(path)
    t.add("personal-performance", "Reach 2.0k Elo", 0.8, "2027-03-01", today=TODAY)
    t.resolve(1, False, today=TODAY)
    t.save()
    reloaded = Tracker(path)
    assert len(reloaded.predictions) == 1
    assert reloaded.get(1).outcome is False
    assert reloaded.add("cs2-matches", "y", 0.5, "2027-01-01", today=TODAY).id == 2


def test_list_filters(tracker):
    tracker.add("cs2-matches", "a", 0.6, "2026-12-31", today=TODAY)
    tracker.add("cs2-tournaments", "b", 0.6, "2026-12-31", today=TODAY)
    tracker.resolve(1, True)
    assert [p.id for p in tracker.list(topic="cs2-matches")] == [1]
    assert [p.id for p in tracker.list(open_only=True)] == [2]


def test_report_accuracy_brier_calibration_overdue(tracker):
    tracker.add("cs2-matches", "a", 0.9, "2026-12-17", today=TODAY)
    tracker.add("cs2-matches", "b", 0.6, "2026-12-17", today=TODAY)
    tracker.add("cs2-tournaments", "c", 0.7, "2026-12-17", today=TODAY)
    tracker.add("cs2-tournaments", "d", 0.75, "2026-12-17", today=TODAY)
    tracker.resolve(1, True)   # brier 0.01
    tracker.resolve(2, False)  # brier 0.36
    tracker.resolve(3, True)   # brier 0.09

    report = tracker.report(today=date(2026, 12, 20))
    assert report.overall.total == 4 and report.overall.resolved == 3
    assert report.overall.correct == 2
    assert report.overall.accuracy == pytest.approx(2 / 3)
    assert report.overall.brier == pytest.approx((0.01 + 0.36 + 0.09) / 3)
    matches = report.by_topic["cs2-matches"]
    assert (matches.resolved, matches.correct) == (2, 1)
    assert matches.brier == pytest.approx(0.185)
    assert report.by_topic["personal-performance"].accuracy is None
    assert dict((l, (n, r)) for l, n, r in report.calibration) == {
        "60-69%": (1, 0.0), "70-79%": (1, 1.0), "90-100%": (1, 1.0)}
    assert [p.id for p in report.overdue] == [4]


def test_report_empty(tracker):
    report = tracker.report(today=TODAY)
    assert report.overall.total == 0 and report.overall.brier is None
    assert report.calibration == [] and report.overdue == []


def test_cli_end_to_end(tmp_path, capsys):
    f = str(tmp_path / "p.json")
    assert main(["--file", f, "add", "cs2-matches", "Team A wins", "-c", "0.7",
                 "-d", "2026-12-18"], today=TODAY) == 0
    assert main(["--file", f, "add", "cs2-matches", "Team B wins", "-c", "0.6",
                 "-d", "2026-12-18"], today=TODAY) == 0
    assert main(["--file", f, "resolve", "1", "true", "--note", "2-0"], today=TODAY) == 0
    assert main(["--file", f, "list", "--open"], today=TODAY) == 0
    out = capsys.readouterr().out
    assert "Added #1" in out and "Resolved #1 as true" in out
    assert "#2" in out.splitlines()[-1]

    assert main(["--file", f, "report"], today=date(2026, 12, 19)) == 0
    out = capsys.readouterr().out
    assert "100%" in out and "0.090" in out
    assert "Past deadline" in out and "#2" in out


def test_cli_reports_errors(tmp_path, capsys):
    f = str(tmp_path / "p.json")
    assert main(["--file", f, "resolve", "5", "true"]) == 1
    assert "no prediction" in capsys.readouterr().err
