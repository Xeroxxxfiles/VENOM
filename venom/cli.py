"""Command line interface: python -m venom <command> ..."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date

from .core import DEFAULT_TOPICS, Report, Tracker, TrackerError

DEFAULT_FILE = os.environ.get("VENOM_FILE", "predictions.json")


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.0f}%"


def format_report(report: Report) -> str:
    lines = ["Topic                   Total  Resolved  Correct  Accuracy  Brier"]
    for stats in [*report.by_topic.values(), report.overall]:
        brier = "-" if stats.brier is None else f"{stats.brier:.3f}"
        lines.append(
            f"{stats.topic:<22} {stats.total:>6} {stats.resolved:>9} {stats.correct:>8}"
            f" {_pct(stats.accuracy):>9}  {brier}"
        )
    if report.calibration:
        lines += ["", "Calibration (stated confidence vs. how often it came true)"]
        for label, n, hit_rate in report.calibration:
            lines.append(f"  {label:<8} n={n:<3} came true {_pct(hit_rate)}")
    if report.overdue:
        lines += ["", "Past deadline, still to resolve:"]
        for p in report.overdue:
            lines.append(f"  #{p.id} [{p.topic}] {p.claim} (due {p.deadline})")
    lines += ["", "Brier score: 0 is perfect, 0.25 is a coin flip at 50%."]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="venom", description="Track and score predictions.")
    parser.add_argument("--file", default=DEFAULT_FILE, help="JSON file (default: %(default)s)")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="record a prediction")
    add.add_argument("topic", choices=DEFAULT_TOPICS)
    add.add_argument("claim")
    add.add_argument("--confidence", "-c", type=float, required=True,
                     help="probability it comes true, 0.5 to 1.0 (e.g. 0.7)")
    add.add_argument("--deadline", "-d", required=True, help="date it resolves, YYYY-MM-DD")

    res = sub.add_parser("resolve", help="mark a prediction as true or false")
    res.add_argument("id", type=int)
    res.add_argument("outcome", choices=["true", "false"])
    res.add_argument("--note", default="")

    ls = sub.add_parser("list", help="list predictions")
    ls.add_argument("--topic", choices=DEFAULT_TOPICS)
    ls.add_argument("--open", action="store_true", help="only unresolved")

    sub.add_parser("report", help="accuracy and calibration report")
    return parser


def main(argv: list[str] | None = None, today: date | None = None) -> int:
    args = build_parser().parse_args(argv)
    tracker = Tracker(args.file)
    try:
        if args.command == "add":
            p = tracker.add(args.topic, args.claim, args.confidence, args.deadline, today=today)
            tracker.save()
            print(f"Added #{p.id} [{p.topic}] {p.claim} @ {_pct(p.confidence)} by {p.deadline}")
        elif args.command == "resolve":
            p = tracker.resolve(args.id, args.outcome == "true", args.note, today=today)
            tracker.save()
            print(f"Resolved #{p.id} as {args.outcome}")
        elif args.command == "list":
            for p in tracker.list(args.topic, args.open):
                status = "open" if not p.resolved else ("TRUE" if p.outcome else "FALSE")
                print(f"#{p.id:<3} {status:<5} [{p.topic}] {p.claim} "
                      f"@ {_pct(p.confidence)} by {p.deadline}")
        elif args.command == "report":
            print(format_report(tracker.report(today=today)))
    except TrackerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
