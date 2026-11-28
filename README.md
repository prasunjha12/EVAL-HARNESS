# EVAL-HARNESS

[![tests](https://github.com/prasunjha12/EVAL-HARNESS/actions/workflows/tests.yml/badge.svg)](https://github.com/prasunjha12/EVAL-HARNESS/actions/workflows/tests.yml)

A minimal, **zero-dependency** LLM eval harness: `cases -> target -> graders -> SQLite -> report diff`.

Built to be the measurement layer for an agent project, and generic enough to open-source.
The harness knows nothing about your agent. A "target" is anything that turns a `Case` into a `dict`.

## Why this shape

- **Cases are yours.** 20 hand-written cases ship here as a starting point; the real artifact is
  the set you write for your own agent. Never download your eval set.
- **Graders are code.** Each one gets a known-pass and a known-fail test. A grader that always
  passes is worse than no grader, because it lies to you.
- **Caching is not optional.** Re-running after a one-line prompt change must only cost money on
  behaviour that changed. Cache key = `target.config_hash + case.input`.
- **Repeats, not single runs.** LLM output is non-deterministic. `--repeats 3` gives you variance
  instead of ghosts.
- **The diff is the product.** A pass rate alone is useless. `compare` names the regression.

## Quickstart (no pip install needed)

```bash
git clone https://github.com/prasunjha12/EVAL-HARNESS.git
cd EVAL-HARNESS
export PYTHONPATH=src

python3 -m evals.cli list-graders
python3 -m evals.cli run --target oracle  --cases cases    # expect 100%  (proves graders can go green)
python3 -m evals.cli run --target garbage --cases cases    # expect 0%    (proves graders can go red)
python3 -m evals.cli list-runs
python3 -m evals.cli compare <run_a> <run_b> --cases cases

python3 -m unittest discover -s tests -v
```

Optional, if you prefer an installed CLI:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e .
evals list-graders
```

## The four contracts

`src/evals/schemas.py` — change these and you rewrite the project.

```python
Case       # id, input, expected_category, expected_tools, reference_answer,
           # must_cite, should_escalate, human_score, tags

Target     # .name, .config_hash, .run(case) -> dict

Grade      # grader, passed, score(0..1), reason

Grader     # (Case, dict) -> Grade
```

A target returns a plain dict. That is what keeps the harness generic: your agent can use
pydantic, LangGraph, raw HTTP, whatever — it just has to hand back a dict with the keys your
graders look at.

Targets may attach `_meta` to the output for accounting; the runner strips it before grading:

```python
{"category": "network", "action": "draft_reply", ..., "_meta": {"cost_usd": 0.0031, "latency_ms": 1180}}
```

## CLI

| Command | What it does |
|---|---|
| `run --target NAME --cases DIR` | Execute the suite, grade, persist, write `runs/<id>.md` |
| `compare RUN_A RUN_B --cases DIR` | Overall + per-grader + per-tag diff, regressions called out |
| `list-runs` | Recent runs with pass rate and cost |
| `list-graders` | Registered graders |
| `calibrate RUN_ID --cases DIR` | Judge-vs-human agreement on cases with `human_score` |

Useful flags on `run`: `--repeats 3`, `--concurrency 5`, `--graders a,b`, `--no-cache`,
`--db runs/evals.db`.

## Adding a case

One JSON object per line in `cases/*.jsonl`:

```json
{"id": "net-001", "input": "wifi gone after upgrade...", "expected_category": "network",
 "expected_tools": ["search_docs", "draft_reply"], "must_cite": true,
 "should_escalate": false, "tags": ["upgrade", "easy"]}
```

The loader fails loudly on unknown fields, missing `id`/`input`, and duplicate ids. Silent skips
corrupt your numbers.

**Write 20 cases that fail on your first run and leave them in.** A 100% pass rate reads as a
fake eval set.

## Adding a grader

```python
# src/evals/graders/deterministic.py
@register
def reply_mentions_reboot(case: Case, output: dict) -> Grade:
    ok = "reboot" in (output.get("reply") or "").lower()
    return Grade(grader=reply_mentions_reboot.__name__, passed=ok, score=float(ok),
                 reason="" if ok else "reply never suggests a reboot")
```

Then add a pass case and a fail case to `tests/test_graders.py`. `@register` keys on `__name__`,
so the function name is the CLI name.

Convention: if a case has no expectation for a grader, return `passed=True` with
`reason="n/a: ..."`. Do not fail a case for something it never asked about.

## Adding / wiring a target

```python
# src/evals/targets/triage_agent.py
class TriageAgentTarget(BaseTarget):
    name = "triage"

    def __init__(self, model="gpt-4o-mini", prompt_version="v1"):
        super().__init__(model=model, prompt_version=prompt_version)  # -> config_hash

    def run(self, case: Case) -> dict:
        ...  # call your agent
        return {"category": ..., "action": ..., "reply": ..., "citations": [...],
                "tools_called": [...], "confidence": ...,
                "_meta": {"cost_usd": cost, "latency_ms": ms}}
```

`config_hash` is derived from `name + config`, so bumping `prompt_version` automatically
invalidates the cache. That is the whole versioning story — do not hand-manage it.

Register it in `targets/registry.py`, then:

```bash
python3 -m evals.cli run --target triage --cases cases --repeats 3
```

## Calibration (the number you quote in interviews)

1. Hand-label 40 cases: set `"human_score": 1..5` on each.
2. Run the judge grader on a real run: `--graders judge_reply_quality`.
3. `evals calibrate <run_id> --cases cases` -> agreement %.

Below ~85%, fix the judge prompt, not the cases. Store the agreement number; it is your
credibility. The judge needs `OPENAI_API_KEY` (see `.env.example`); everything else runs offline.

## Definition of done

You are finished when `compare` catches a regression you deliberately introduced, names the
affected tag, reports cost per run — and you trust the number enough to gate a merge on it.

## Layout

```
cases/                  hand-written cases (jsonl)
src/evals/
  schemas.py            Case, Grade, CaseResult, Run
  cases.py              jsonl loader with hard validation
  runner.py             concurrency, repeats, cache, persistence
  store.py              SQLite: runs, case_results, grades, cache
  report.py             markdown report + run diff
  cli.py                run / compare / list-runs / list-graders / calibrate
  targets/              base protocol, oracle+garbage fixtures, your agent
  graders/              registry, deterministic graders, LLM judge
tests/                  grader + runner tests (stdlib unittest)
runs/                   sqlite db + reports (gitignored)
```
