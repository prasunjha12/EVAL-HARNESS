"""Grader registry.

A grader is any callable (Case, dict) -> Grade. It is registered under its
__name__, so the function name IS the CLI name. Keep them named accordingly.
"""

from __future__ import annotations

from typing import Callable

from ..schemas import Case, Grade

GraderFn = Callable[[Case, dict], Grade]

_REGISTRY: dict[str, GraderFn] = {}

# Deterministic graders run by default. The LLM judge is opt-in (costs money).
DEFAULT_GRADERS = [
    "schema_valid",
    "category_match",
    "tool_set_match",
    "escalation_correct",
    "groundedness",
]


def register(fn: GraderFn) -> GraderFn:
    name = fn.__name__
    if name in _REGISTRY:
        raise ValueError(f"grader {name!r} registered twice")
    _REGISTRY[name] = fn
    return fn


def available() -> list[str]:
    return sorted(_REGISTRY)


def get_grader(name: str) -> GraderFn:
    try:
        return _REGISTRY[name]
    except KeyError:
        raise KeyError(f"unknown grader {name!r}; available: {', '.join(available())}") from None


def resolve_graders(names: list[str] | str | None) -> list[GraderFn]:
    if names is None:
        names = DEFAULT_GRADERS
    elif isinstance(names, str):
        names = [n.strip() for n in names.split(",") if n.strip()]
    return [get_grader(n) for n in names]


def not_applicable(grader_name: str, why: str) -> Grade:
    """Convention: absent expectation => pass, and say so. Never fail on n/a."""
    return Grade(grader=grader_name, passed=True, score=1.0, reason=f"n/a: {why}")
