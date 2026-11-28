"""Every grader needs a known-pass AND a known-fail test.

A grader that always passes is worse than no grader, because it lies to you.
"""

from __future__ import annotations

import unittest

from evals.graders import DEFAULT_GRADERS, available, get_grader
from evals.graders.deterministic import (
    category_match,
    escalation_correct,
    groundedness,
    schema_valid,
    tool_set_match,
)
from evals.schemas import Case


def make_case(**overrides) -> Case:
    base = {"id": "t-1", "input": "something broke"}
    base.update(overrides)
    return Case(**base)


def good_output(**overrides) -> dict:
    out = {
        "category": "network",
        "action": "draft_reply",
        "reply": "Run lspci and install the matching driver.",
        "citations": ["doc:1"],
        "tools_called": ["search_docs", "draft_reply"],
        "confidence": 0.8,
    }
    out.update(overrides)
    return out


class RegistryTest(unittest.TestCase):
    def test_default_graders_are_registered(self):
        for name in DEFAULT_GRADERS:
            self.assertIn(name, available())
            self.assertTrue(callable(get_grader(name)))

    def test_judge_is_opt_in(self):
        self.assertIn("judge_reply_quality", available())
        self.assertNotIn("judge_reply_quality", DEFAULT_GRADERS)

    def test_unknown_grader_raises(self):
        with self.assertRaises(KeyError):
            get_grader("does_not_exist")


class SchemaValidTest(unittest.TestCase):
    def test_pass(self):
        self.assertTrue(schema_valid(make_case(), good_output()).passed)

    def test_fail_bad_action(self):
        grade = schema_valid(make_case(), good_output(action="do_magic"))
        self.assertFalse(grade.passed)
        self.assertIn("action", grade.reason)

    def test_fail_empty_reply_for_draft(self):
        self.assertFalse(schema_valid(make_case(), good_output(reply="  ")).passed)

    def test_fail_confidence_out_of_range(self):
        self.assertFalse(schema_valid(make_case(), good_output(confidence=1.7)).passed)

    def test_fail_non_dict(self):
        self.assertFalse(schema_valid(make_case(), ["not", "a", "dict"]).passed)


class CategoryMatchTest(unittest.TestCase):
    def test_pass_case_insensitive(self):
        grade = category_match(make_case(expected_category="network"), good_output(category="Network"))
        self.assertTrue(grade.passed)

    def test_fail(self):
        grade = category_match(make_case(expected_category="sound"), good_output())
        self.assertFalse(grade.passed)
        self.assertIn("expected 'sound'", grade.reason)

    def test_not_applicable_passes(self):
        grade = category_match(make_case(), good_output(category="anything"))
        self.assertTrue(grade.passed)
        self.assertIn("n/a", grade.reason)


class ToolSetMatchTest(unittest.TestCase):
    def test_pass(self):
        case = make_case(expected_tools=["search_docs", "draft_reply"])
        self.assertTrue(tool_set_match(case, good_output()).passed)

    def test_fail_missing_tool(self):
        case = make_case(expected_tools=["search_docs", "escalate"])
        grade = tool_set_match(case, good_output())
        self.assertFalse(grade.passed)
        self.assertIn("missing=", grade.reason)

    def test_not_applicable(self):
        self.assertTrue(tool_set_match(make_case(), good_output()).passed)


class EscalationCorrectTest(unittest.TestCase):
    def test_pass_when_expected(self):
        case = make_case(should_escalate=True)
        self.assertTrue(escalation_correct(case, good_output(action="escalate")).passed)

    def test_fail_when_missed(self):
        case = make_case(should_escalate=True)
        grade = escalation_correct(case, good_output(action="draft_reply"))
        self.assertFalse(grade.passed)

    def test_fail_when_over_escalated(self):
        case = make_case(should_escalate=False)
        self.assertFalse(escalation_correct(case, good_output(action="escalate")).passed)

    def test_not_applicable(self):
        self.assertTrue(escalation_correct(make_case(), good_output()).passed)


class GroundednessTest(unittest.TestCase):
    def test_pass_with_citation(self):
        self.assertTrue(groundedness(make_case(must_cite=True), good_output()).passed)

    def test_fail_without_citation(self):
        grade = groundedness(make_case(must_cite=True), good_output(citations=[]))
        self.assertFalse(grade.passed)
        self.assertIn("no citations", grade.reason)

    def test_not_applicable(self):
        self.assertTrue(groundedness(make_case(), good_output(citations=[])).passed)


if __name__ == "__main__":
    unittest.main()
