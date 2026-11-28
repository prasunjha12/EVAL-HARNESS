"""Markdown reports and run diffs.

The diff is the product. A bare pass rate tells you nothing about what changed.
"""

from __future__ import annotations

from collections import defaultdict

from .schemas import Case, CaseResult, Run

REGRESSION_THRESHOLD = 0.02  # 2 percentage points


def _pct(num: int, den: int) -> str:
    return f"{num / den:.1%}" if den else "n/a"


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[idx]


def _grader_stats(run: Run) -> dict[str, list[int]]:
    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for result in run.results:
        for grade in result.grades:
            stats[grade.grader][1] += 1
            stats[grade.grader][0] += int(grade.passed)
    return dict(stats)


def _tag_stats(run: Run, cases: dict[str, Case]) -> dict[str, list[int]]:
    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for result in run.results:
        case = cases.get(result.case_id)
        if case is None:
            continue
        for tag in case.tags or ["(untagged)"]:
            stats[tag][1] += 1
            stats[tag][0] += int(result.passed)
    return dict(stats)


def _failure_lines(run: Run, limit: int = 15) -> list[str]:
    lines: list[str] = []
    for result in run.results:
        if result.passed:
            continue
        if result.error:
            lines.append(f"- `{result.case_id}` **error**: {result.error}")
        else:
            failed = [g for g in result.grades if not g.passed]
            detail = "; ".join(f"{g.grader}: {g.reason}" for g in failed)
            lines.append(f"- `{result.case_id}` {detail}")
        if len(lines) >= limit:
            lines.append(f"- ... ({sum(1 for r in run.results if not r.passed) - limit} more)")
            break
    return lines


def render_run(run: Run, cases: dict[str, Case]) -> str:
    total = len(run.results)
    passed = sum(1 for r in run.results if r.passed)
    latencies = [r.latency_ms for r in run.results]

    lines = [
        f"# Run `{run.run_id}`",
        "",
        f"- target: **{run.target}** (`{run.config_hash}`)",
        f"- created: {run.created_at}",
        f"- cases executed: {total}",
        f"- **pass rate: {_pct(passed, total)}** ({passed}/{total})",
        f"- cost: ${run.cost_usd:.4f} | duration: {run.duration_ms / 1000:.1f}s",
        f"- latency: p50 {_percentile(latencies, 0.50):.0f}ms, p95 {_percentile(latencies, 0.95):.0f}ms",
        "",
        "## By grader",
        "",
        "| grader | pass | rate |",
        "|---|---|---|",
    ]
    for grader, (ok, den) in sorted(_grader_stats(run).items()):
        lines.append(f"| {grader} | {ok}/{den} | {_pct(ok, den)} |")

    tag_stats = _tag_stats(run, cases)
    if tag_stats:
        lines += ["", "## By tag", "", "| tag | pass | rate |", "|---|---|---|"]
        for tag, (ok, den) in sorted(tag_stats.items()):
            lines.append(f"| {tag} | {ok}/{den} | {_pct(ok, den)} |")

    failures = _failure_lines(run)
    lines += ["", "## Failures", ""]
    lines += failures if failures else ["_none_"]
    lines.append("")
    return "\n".join(lines)


def render_compare(a: Run, b: Run, cases: dict[str, Case]) -> tuple[str, bool]:
    """Diff run A (baseline) against run B (candidate). Regressions called out.

    Returns a tuple of (markdown report, has_regressions)."""

    def rate(run: Run) -> tuple[int, int]:
        return sum(1 for r in run.results if r.passed), len(run.results)

    a_ok, a_n = rate(a)
    b_ok, b_n = rate(b)
    a_rate = a_ok / a_n if a_n else 0.0
    b_rate = b_ok / b_n if b_n else 0.0
    delta = b_rate - a_rate

    lines = [
        f"# Compare `{a.run_id}` -> `{b.run_id}`",
        "",
        f"- baseline: **{a.target}** (`{a.config_hash}`)",
        f"- candidate: **{b.target}** (`{b.config_hash}`)",
        f"- pass rate: {_pct(a_ok, a_n)} -> {_pct(b_ok, b_n)}  ({delta:+.1%})",
        f"- cost: ${a.cost_usd:.4f} -> ${b.cost_usd:.4f}",
        f"- duration: {a.duration_ms / 1000:.1f}s -> {b.duration_ms / 1000:.1f}s",
        "",
        "## By grader",
        "",
        "| grader | baseline | candidate | delta |",
        "|---|---|---|---|",
    ]

    a_graders = _grader_stats(a)
    b_graders = _grader_stats(b)
    for grader in sorted(set(a_graders) | set(b_graders)):
        a_g_ok, a_g_n = a_graders.get(grader, [0, 0])
        b_g_ok, b_g_n = b_graders.get(grader, [0, 0])
        a_g = a_g_ok / a_g_n if a_g_n else 0.0
        b_g = b_g_ok / b_g_n if b_g_n else 0.0
        flag = " **REGRESSION**" if (a_g_n and b_g_n and b_g < a_g - REGRESSION_THRESHOLD) else ""
        lines.append(f"| {grader} | {_pct(a_g_ok, a_g_n)} | {_pct(b_g_ok, b_g_n)} | {b_g - a_g:+.1%}{flag} |")

    a_tags = _tag_stats(a, cases)
    b_tags = _tag_stats(b, cases)
    if a_tags or b_tags:
        lines += ["", "## By tag", "", "| tag | baseline | candidate | delta |", "|---|---|---|---|"]
        for tag in sorted(set(a_tags) | set(b_tags)):
            a_t_ok, a_t_n = a_tags.get(tag, [0, 0])
            b_t_ok, b_t_n = b_tags.get(tag, [0, 0])
            a_t = a_t_ok / a_t_n if a_t_n else 0.0
            b_t = b_t_ok / b_t_n if b_t_n else 0.0
            flag = " **REGRESSION**" if (a_t_n and b_t_n and b_t < a_t - REGRESSION_THRESHOLD) else ""
            lines.append(f"| {tag} | {_pct(a_t_ok, a_t_n)} | {_pct(b_t_ok, b_t_n)} | {b_t - a_t:+.1%}{flag} |")

    regressions = [
        tag
        for tag in set(a_tags) & set(b_tags)
        if a_tags[tag][1] and b_tags[tag][1]
        and (b_tags[tag][0] / b_tags[tag][1]) < (a_tags[tag][0] / a_tags[tag][1]) - REGRESSION_THRESHOLD
    ]
    lines += ["", "## Verdict", ""]
    if regressions:
        lines.append(f"Regressed on: {', '.join(f'`{t}`' for t in sorted(regressions))}")
    elif delta < -REGRESSION_THRESHOLD:
        lines.append("Overall pass rate dropped, but no single tag explains it.")
    else:
        lines.append("No regressions detected.")
    lines.append("")
    return "\n".join(lines), bool(regressions)


def summarise_failures(results: list[CaseResult], limit: int = 10) -> list[str]:
    out: list[str] = []
    for result in results:
        if result.passed:
            continue
        reason = result.error or "; ".join(g.reason for g in result.grades if not g.passed)
        out.append(f"{result.case_id}: {reason}")
        if len(out) >= limit:
            break
    return out
