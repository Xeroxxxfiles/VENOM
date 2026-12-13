"""venom: one source brief in, every format out.

  venom extract REPORT.md -o brief.json       raw document -> source brief (review it before rendering)
  venom render brief.json -o out/             brief -> playbook, exec brief, launch thread (parallel)
  venom render brief.json --dry-run           print the prompts without calling the API
  venom lint brief.json out/                  check existing outputs against the brief and format specs
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import anthropic

from . import brief as brief_mod
from . import engine, formats
from .lint import lint


def _client() -> anthropic.AsyncAnthropic:
    # Resolves ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN or an `ant auth login` profile.
    return anthropic.AsyncAnthropic()


def cmd_extract(args: argparse.Namespace) -> int:
    document = Path(args.report).read_text(encoding="utf-8")
    source = asyncio.run(engine.extract(_client(), document, model=args.model))
    text = json.dumps(source, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    unverified = [c["statement"] for c in source["claims"] if c["status"] == "unverified"]
    if unverified:
        print("\nUnverified claims (outputs will present these as targets, not results):", file=sys.stderr)
        for statement in unverified:
            print(f"  - {statement}", file=sys.stderr)
    print("\nReview the brief before rendering: every output repeats it.", file=sys.stderr)
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    source = brief_mod.load(args.brief)
    specs = formats.select(args.formats)

    if args.dry_run:
        print("=== system (shared by every format) ===\n" + engine.render_system(source))
        for spec in specs:
            print(f"\n=== user: {spec.id} ===\n" + engine.format_request(source, spec))
        return 0

    results = asyncio.run(
        engine.render_all(_client(), source, specs, model=args.model, effort=args.effort, max_repairs=args.max_repairs)
    )
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for r in results:
        path = out / r.spec.filename
        path.write_text(r.text, encoding="utf-8")
        status = "ok" if not r.issues else f"{len(r.issues)} issue(s)"
        print(f"{path}  [{status}, {r.attempts} attempt(s)]")
        for issue in r.issues:
            print(f"  - {issue.message}")
        failed += bool(r.issues)
    return 1 if failed else 0


def cmd_lint(args: argparse.Namespace) -> int:
    source = brief_mod.load(args.brief)
    directory = Path(args.directory)
    checked = 0
    issues = []
    for spec in formats.select(args.formats):
        path = directory / spec.filename
        if not path.exists():
            continue
        checked += 1
        issues += lint(path.read_text(encoding="utf-8"), spec, source)
    if not checked:
        print(f"no outputs found in {directory}", file=sys.stderr)
        return 1
    for issue in issues:
        print(issue)
    print(f"{checked} output(s) checked, {len(issues)} issue(s)")
    return 1 if issues else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="venom", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("extract", help="turn a finished document into a source brief")
    p.add_argument("report")
    p.add_argument("-o", "--output", help="write the brief here instead of stdout")
    p.add_argument("--model", default=engine.MODEL)
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("render", help="render every format from a source brief")
    p.add_argument("brief")
    p.add_argument("-o", "--output", default="out")
    p.add_argument("-f", "--formats", type=lambda s: s.split(","), help="comma-separated format ids (default: all)")
    p.add_argument("--model", default=engine.MODEL)
    p.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], help="override each format's effort")
    p.add_argument("--max-repairs", type=int, default=1, help="repair rounds after a failed lint (default 1)")
    p.add_argument("--dry-run", action="store_true", help="print the prompts and exit")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("lint", help="check rendered outputs against the brief and format specs")
    p.add_argument("brief")
    p.add_argument("directory")
    p.add_argument("-f", "--formats", type=lambda s: s.split(","))
    p.set_defaults(func=cmd_lint)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (brief_mod.BriefError, engine.EngineError, ValueError, FileNotFoundError) as exc:
        print(f"venom: {exc}", file=sys.stderr)
        return 2
    except anthropic.APIStatusError as exc:
        print(f"venom: API error {exc.status_code}: {exc.message} (request id: {exc.request_id})", file=sys.stderr)
        return 3
    except anthropic.APIConnectionError as exc:
        print(f"venom: could not reach the API: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
