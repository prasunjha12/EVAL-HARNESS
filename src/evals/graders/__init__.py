"""Importing this package registers every grader."""

from . import deterministic, judge  # noqa: F401  (side effect: @register)
from .registry import (
    DEFAULT_GRADERS,
    GraderFn,
    available,
    get_grader,
    not_applicable,
    register,
    resolve_graders,
)

__all__ = [
    "DEFAULT_GRADERS",
    "GraderFn",
    "available",
    "get_grader",
    "not_applicable",
    "register",
    "resolve_graders",
]
