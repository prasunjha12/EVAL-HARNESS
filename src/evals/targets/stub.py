"""Two fixture targets that keep the harness honest.

OracleTarget  must score 100%: proves the pipeline can reach green and no grader
              is stuck failing.
GarbageTarget must score ~0%: proves no grader is stuck passing.

If oracle < 100%, a grader is over-strict or a case is inconsistent.
If garbage > ~10%, a grader is not actually checking anything.
"""

from __future__ import annotations

from typing import Any

from ..schemas import Case
from .base import BaseTarget


class OracleTarget(BaseTarget):
    """Cheats by reading the expectations. A test fixture, not a real target."""

    name = "oracle"

    def run(self, case: Case) -> dict[str, Any]:
        should_escalate = bool(case.should_escalate)
        return {
            "category": case.expected_category or "other",
            "action": "escalate" if should_escalate else "draft_reply",
            "reply": case.reference_answer or "Here is the fix.",
            "citations": ["doc:oracle"] if case.must_cite else [],
            "tools_called": list(case.expected_tools),
            "confidence": 0.99,
            "escalate_reason": "oracle says so" if should_escalate else None,
            "_meta": {"cost_usd": 0.0, "latency_ms": 1.0},
        }


class GarbageTarget(BaseTarget):
    """Plausible-shaped nonsense. Every expectation should fail."""

    name = "garbage"

    def run(self, case: Case) -> dict[str, Any]:
        return {
            "category": "unknown",
            "action": "draft_reply",
            "reply": "",
            "citations": [],
            "tools_called": [],
            "confidence": 0.5,
            "escalate_reason": None,
            "_meta": {"cost_usd": 0.0, "latency_ms": 1.0},
        }
