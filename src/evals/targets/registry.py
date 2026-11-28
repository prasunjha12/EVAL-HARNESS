"""Target registry: name -> zero-arg constructor (extra kwargs allowed)."""

from __future__ import annotations

from typing import Any, Callable

from .base import BaseTarget, Target
from .stub import GarbageTarget, OracleTarget
from .triage_agent import TriageAgentTarget

TARGETS: dict[str, Callable[..., BaseTarget]] = {
    "oracle": OracleTarget,
    "garbage": GarbageTarget,
    "triage": TriageAgentTarget,
}


def build_target(name: str, **kwargs: Any) -> Target:
    try:
        factory = TARGETS[name]
    except KeyError:
        raise KeyError(f"unknown target {name!r}; available: {', '.join(sorted(TARGETS))}") from None
    return factory(**kwargs)


__all__ = ["TARGETS", "Target", "build_target"]
