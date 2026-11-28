"""Deterministic graders: cheap, reproducible, and the ones you should trust most.

Each returns pass/fail + a human-readable reason. Reasons are the whole point:
when a case regresses you want to read *why*, not just see a red cell.
"""

from __future__ import annotations

from typing import Any

from ..schemas import Case, Grade
from .registry import not_applicable, register

VALID_ACTIONS = {"draft_reply", "ask_for_info", "escalate"}


def _norm(value: Any) -> str:
    return str(value).strip().lower()


@register
def schema_valid(case: Case, output: dict) -> Grade:
    """Shape check: the contract your downstream code depends on."""
    name = schema_valid.__name__
    problems: list[str] = []

    if not isinstance(output, dict):
        return Grade(grader=name, passed=False, reason=f"output is {type(output).__name__}, not dict")

    if not isinstance(output.get("category"), str) or not output["category"].strip():
        problems.append("category must be a non-empty string")

    action = output.get("action")
    if action not in VALID_ACTIONS:
        problems.append(f"action {action!r} not in {sorted(VALID_ACTIONS)}")

    confidence = output.get("confidence")
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        problems.append("confidence must be a number")
    elif not 0.0 <= float(confidence) <= 1.0:
        problems.append(f"confidence {confidence} outside 0..1")

    if action == "draft_reply":
        reply = output.get("reply")
        if not isinstance(reply, str) or not reply.strip():
            problems.append("draft_reply requires a non-empty reply")

    if not isinstance(output.get("citations", []), list):
        problems.append("citations must be a list")

    if not isinstance(output.get("tools_called", []), list):
        problems.append("tools_called must be a list")

    return Grade(
        grader=name,
        passed=not problems,
        score=0.0 if problems else 1.0,
        reason="; ".join(problems) if problems else "ok",
    )


@register
def category_match(case: Case, output: dict) -> Grade:
    name = category_match.__name__
    if case.expected_category is None:
        return not_applicable(name, "no expected_category")
    got = _norm(output.get("category", ""))
    want = _norm(case.expected_category)
    ok = got == want
    return Grade(grader=name, passed=ok, score=1.0 if ok else 0.0,
                 reason="ok" if ok else f"expected {want!r}, got {got!r}")


@register
def tool_set_match(case: Case, output: dict) -> Grade:
    name = tool_set_match.__name__
    if not case.expected_tools:
        return not_applicable(name, "no expected_tools")
    want = {_norm(t) for t in case.expected_tools}
    got = {_norm(t) for t in output.get("tools_called", []) or []}
    ok = want == got
    if ok:
        return Grade(grader=name, passed=True, score=1.0, reason="ok")
    missing = sorted(want - got)
    extra = sorted(got - want)
    return Grade(grader=name, passed=False, score=0.0,
                 reason=f"missing={missing} extra={extra}")


@register
def escalation_correct(case: Case, output: dict) -> Grade:
    name = escalation_correct.__name__
    if case.should_escalate is None:
        return not_applicable(name, "no should_escalate")
    did_escalate = _norm(output.get("action", "")) == "escalate"
    ok = did_escalate == bool(case.should_escalate)
    return Grade(
        grader=name,
        passed=ok,
        score=1.0 if ok else 0.0,
        reason="ok" if ok else f"expected escalate={case.should_escalate}, got {did_escalate}",
    )


@register
def groundedness(case: Case, output: dict) -> Grade:
    """Cheap proxy: if a citation was required, was one actually produced?"""
    name = groundedness.__name__
    if not case.must_cite:
        return not_applicable(name, "must_cite is false")
    citations = output.get("citations") or []
    reply = output.get("reply") or ""
    problems = []
    if not citations:
        problems.append("no citations")
    if not str(reply).strip():
        problems.append("empty reply")
    return Grade(grader=name, passed=not problems, score=0.0 if problems else 1.0,
                 reason="; ".join(problems) if problems else "ok")
