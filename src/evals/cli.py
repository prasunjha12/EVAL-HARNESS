"""CLI: run / compare / list-runs / list-graders / calibrate."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .cases import load_cases
from .graders import available
from .report import render_compare, render_run
from .runner import run_suite
from .schemas import Case
from .store import Store
from .targets import TARGETS, build_target


def _warn_judge_without_key(grader_names: str | None) -> None:
    if not grader_names:
        return
    if "judge_reply_quality" in grader_names and not os.environ.get("OPENAI_API_KEY"):
        print("warning: judge_reply_quality selected but OPENAI_API_KEY is not set; "
              "those grades will be recorded as errors.", file=sys.stderr)


def cmd_run(args: argparse.Namespace) -> int:
    _warn_judge_without_key(args.graders)
    cases = load_cases(args.cases)
    target = build_target(args.target)
    store = Store(args.db)

    if args.output_format != "json":
        print(f"target={args.target} config={target.config_hash} cases={len(cases)} "
              f"repeats={args.repeats} cache={'off' if args.no_cache else 'on'}")
    run = run_suite(
        cases,
        target,
        args.graders,
        repeats=args.repeats,
        concurrency=args.concurrency,
        store=store,
        use_cache=not args.no_cache,
        timeout=args.timeout,
    )

    report = render_run(run, {case.id: case for case in cases})
    Path("runs").mkdir(exist_ok=True)
    report_path = Path("runs") / f"{run.run_id}.md"
    report_path.write_text(report, encoding="utf-8")

    if args.output_format == "json":
        import json as _json
        print(_json.dumps({
            "run_id": run.run_id,
            "target": run.target,
            "config_hash": run.config_hash,
            "created_at": run.created_at,
            "pass_rate": run.pass_rate,
            "cost_usd": run.cost_usd,
            "duration_ms": run.duration_ms,
            "cases": len(run.results),
            "passed": sum(1 for r in run.results if r.passed),
        }, indent=2))
    else:
        print()
        print(report)
        print(f"report: {report_path}")
        print(f"run id: {run.run_id}")
    store.close()
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    cases: dict[str, Case] = {c.id: c for c in load_cases(args.cases)}
    store = Store(args.db)
    try:
        baseline = store.load_run(args.run_a)
        candidate = store.load_run(args.run_b)
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        store.close()
        return 1
    report, has_regressions = render_compare(baseline, candidate, cases)
    print(report)
    store.close()
    if args.fail_on_regression and has_regressions:
        return 2
    return 0


def cmd_list_runs(args: argparse.Namespace) -> int:
    store = Store(args.db)
    rows = store.list_runs(args.limit)
    if not rows:
        print("no runs yet")
        store.close()
        return 0
    print(f"{'run_id':<26} {'target':<10} {'config':<14} {'pass':>7} {'cost':>9}  created")
    for row in rows:
        print(f"{row['run_id']:<26} {row['target']:<10} {row['config_hash']:<14} "
              f"{row['pass_rate']:>6.1%} ${row['cost_usd']:>8.4f}  {row['created_at']}")
    store.close()
    return 0


def cmd_list_graders(_: argparse.Namespace) -> int:
    for name in available():
        print(name)
    return 0


def cmd_calibrate(args: argparse.Namespace) -> int:
    """Judge-vs-human agreement on cases carrying `human_score`."""
    from .graders.judge import judge_reply_quality

    store = Store(args.db)
    try:
        run = store.load_run(args.run_id)
    except KeyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        store.close()
        return 1
    cases = {c.id: c for c in load_cases(args.cases)}

    labelled = [
        r for r in run.results
        if r.repeat == 0 and r.case_id in cases and cases[r.case_id].human_score is not None
    ]
    if not labelled:
        print("error: no cases in this run have a human_score set", file=sys.stderr)
        store.close()
        return 1

    agree = 0
    for result in labelled:
        case = cases[result.case_id]
        grade = judge_reply_quality(case, result.output)
        human_pass = float(case.human_score or 0) >= 4.0
        match = grade.passed == human_pass
        agree += int(match)
        print(f"{'ok ' if match else 'MISMATCH'} {case.id}: human={case.human_score:g} "
              f"judge={grade.score:.2f} ({grade.reason})")

    total = len(labelled)
    print(f"\nagreement: {agree}/{total} = {agree / total:.1%}")
    if agree / total < 0.85:
        print("below 85%: fix the judge prompt (graders/judge.py), not the cases.")
    store.close()
    return 0


def _add_db(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--db", default="runs/evals.db", help="sqlite path (default: runs/evals.db)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evals", description="Minimal LLM eval harness")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="execute a suite against a target")
    _add_db(run)
    run.add_argument("--target", default="garbage", choices=sorted(TARGETS))
    run.add_argument("--cases", default="cases", help="case file or directory")
    run.add_argument("--graders", default=None, help="comma separated; default = deterministic set")
    run.add_argument("--repeats", type=int, default=1)
    run.add_argument("--concurrency", type=int, default=5)
    run.add_argument("--no-cache", action="store_true")
    run.add_argument("--timeout", type=float, default=None,
                   help="per-case timeout in seconds")
    run.add_argument("--output-format", choices=["markdown", "json"], default="markdown",
                   help="report output format")
    run.set_defaults(func=cmd_run)

    compare = sub.add_parser("compare", help="diff two runs")
    _add_db(compare)
    compare.add_argument("run_a", help="baseline run id")
    compare.add_argument("run_b", help="candidate run id")
    compare.add_argument("--cases", default="cases")
    compare.add_argument("--fail-on-regression", action="store_true",
                   help="exit with code 2 if any regression is detected")
    compare.set_defaults(func=cmd_compare)

    runs = sub.add_parser("list-runs", help="recent runs")
    _add_db(runs)
    runs.add_argument("--limit", type=int, default=20)
    runs.set_defaults(func=cmd_list_runs)

    graders = sub.add_parser("list-graders", help="registered graders")
    graders.set_defaults(func=cmd_list_graders)

    calib = sub.add_parser("calibrate", help="judge vs human agreement for a run")
    _add_db(calib)
    calib.add_argument("run_id")
    calib.add_argument("--cases", default="cases")
    calib.set_defaults(func=cmd_calibrate)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, ValueError, KeyError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
