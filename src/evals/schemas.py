"""The four contracts. Everything else in the harness depends on these shapes.

Keep them boring. If you change them, you rewrite the project.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Case:
    """One test case: an input plus the expectations you are grading against.

    Expectations are optional. A grader must skip (pass, reason "n/a") when its
    expectation is absent -- never fail a case for something it never asked about.
    """

    id: str
    input: str
    expected_category: str | None = None
    expected_tools: list[str] = field(default_factory=list)
    reference_answer: str | None = None
    must_cite: bool = False
    should_escalate: bool | None = None
    human_score: float | None = None  # 1..5, for judge calibration only
    tags: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Case":
        known = set(cls.__dataclass_fields__)
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"unknown field(s) {sorted(unknown)}")
        missing = {"id", "input"} - set(data)
        if missing:
            raise ValueError(f"missing required field(s) {sorted(missing)}")
        if not isinstance(data["input"], str) or not data["input"].strip():
            raise ValueError("input must be a non-empty string")
        return cls(**data)


@dataclass(slots=True)
class Grade:
    """The result of one grader on one case output."""

    grader: str
    passed: bool
    score: float = 0.0  # 0..1, for partial credit / trend lines
    reason: str = ""


@dataclass(slots=True)
class CaseResult:
    """One execution of one case (repeat index distinguishes N runs)."""

    case_id: str
    output: dict[str, Any]
    grades: list[Grade] = field(default_factory=list)
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    error: str | None = None
    repeat: int = 0

    @property
    def passed(self) -> bool:
        return self.error is None and all(g.passed for g in self.grades)


@dataclass(slots=True)
class Run:
    """A full suite execution."""

    run_id: str
    target: str
    config_hash: str
    created_at: str
    results: list[CaseResult] = field(default_factory=list)
    cost_usd: float = 0.0
    duration_ms: float = 0.0

    @property
    def pass_rate(self) -> float:
        if not self.results:
            return 0.0
        return sum(1 for r in self.results if r.passed) / len(self.results)
