"""End-to-end runner tests: fixtures, caching, repeats, persistence, loader."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from evals.cases import load_cases
from evals.runner import run_suite
from evals.schemas import Case
from evals.store import Store
from evals.targets import build_target
from evals.targets.base import BaseTarget

CASES_DIR = Path(__file__).resolve().parents[1] / "cases"


class CountingTarget(BaseTarget):
    """Counts real invocations so we can prove the cache works."""

    name = "counting"

    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def run(self, case: Case) -> dict:
        self.calls += 1
        return {
            "category": case.expected_category or "other",
            "action": "escalate" if case.should_escalate else "draft_reply",
            "reply": "ok",
            "citations": ["doc:1"] if case.must_cite else [],
            "tools_called": list(case.expected_tools),
            "confidence": 0.9,
        }


class BrokenTarget(BaseTarget):
    name = "broken"

    def run(self, case: Case) -> dict:
        raise RuntimeError("upstream timeout")


class RunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / "evals.db")
        self.addCleanup(self.store.close)
        self.cases = load_cases(CASES_DIR)

    def test_oracle_scores_perfect(self):
        run = run_suite(self.cases, build_target("oracle"), store=self.store, progress=False)
        self.assertEqual(run.pass_rate, 1.0, msg=_failures(run))

    def test_garbage_scores_zero(self):
        run = run_suite(self.cases, build_target("garbage"), store=self.store, progress=False)
        self.assertEqual(run.pass_rate, 0.0)

    def test_repeats_expand_executions(self):
        run = run_suite(self.cases, build_target("oracle"), repeats=2, store=self.store, progress=False)
        self.assertEqual(len(run.results), 2 * len(self.cases))

    def test_cache_prevents_second_execution(self):
        target = CountingTarget()
        run_suite(self.cases, target, store=self.store, progress=False)
        first_pass = target.calls
        self.assertEqual(first_pass, len(self.cases))

        run_suite(self.cases, target, store=self.store, progress=False)
        self.assertEqual(target.calls, first_pass, "cached run should not re-execute the target")

    def test_no_cache_always_executes(self):
        target = CountingTarget()
        run_suite(self.cases, target, store=self.store, use_cache=False, progress=False)
        run_suite(self.cases, target, store=self.store, use_cache=False, progress=False)
        self.assertEqual(target.calls, 2 * len(self.cases))

    def test_target_exception_is_recorded_not_raised(self):
        run = run_suite(self.cases, BrokenTarget(), store=self.store, progress=False)
        self.assertEqual(run.pass_rate, 0.0)
        self.assertTrue(all(r.error and "upstream timeout" in r.error for r in run.results))

    def test_meta_is_stripped_and_accounted(self):
        class CostlyTarget(CountingTarget):
            name = "costly"

            def run(self, case: Case) -> dict:
                out = super().run(case)
                out["_meta"] = {"cost_usd": 0.01, "latency_ms": 42.0}
                return out

        run = run_suite(self.cases, CostlyTarget(), store=self.store, progress=False)
        self.assertAlmostEqual(run.cost_usd, 0.01 * len(self.cases))
        self.assertTrue(all("_meta" not in r.output for r in run.results))

    def test_persistence_roundtrip(self):
        run = run_suite(self.cases, build_target("oracle"), store=self.store, progress=False)
        loaded = self.store.load_run(run.run_id)
        self.assertEqual(len(loaded.results), len(run.results))
        self.assertAlmostEqual(loaded.pass_rate, run.pass_rate)
        self.assertEqual(loaded.target, "oracle")
        self.assertTrue(all(r.grades for r in loaded.results))

    def test_empty_suite_rejected(self):
        with self.assertRaises(ValueError):
            run_suite([], build_target("oracle"), progress=False)


class LoaderTest(unittest.TestCase):
    def _write(self, text: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "cases.jsonl"
        path.write_text(text, encoding="utf-8")
        return path

    def test_rejects_unknown_field(self):
        path = self._write(json.dumps({"id": "a", "input": "x", "expectd_category": "typo"}) + "\n")
        with self.assertRaisesRegex(ValueError, "unknown field"):
            load_cases(path)

    def test_rejects_duplicate_id(self):
        line = json.dumps({"id": "a", "input": "x"}) + "\n"
        with self.assertRaisesRegex(ValueError, "duplicate case id"):
            load_cases(self._write(line + line))

    def test_rejects_missing_input(self):
        with self.assertRaisesRegex(ValueError, "missing required"):
            load_cases(self._write(json.dumps({"id": "a"}) + "\n"))

    def test_skips_blank_and_comment_lines(self):
        text = "# a comment\n\n" + json.dumps({"id": "a", "input": "x"}) + "\n"
        self.assertEqual(len(load_cases(self._write(text))), 1)


def _failures(run) -> str:
    return "\n".join(
        f"{r.case_id}: {r.error or [g.reason for g in r.grades if not g.passed]}"
        for r in run.results
        if not r.passed
    )


if __name__ == "__main__":
    unittest.main()
