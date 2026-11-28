"""Case loading with hard validation.

Silent skips corrupt your numbers, so every problem here raises with file:line.
"""

from __future__ import annotations

import json
from pathlib import Path

from .schemas import Case


def load_cases(path: str | Path) -> list[Case]:
    """Load cases from a single .jsonl file or every .jsonl in a directory."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"cases path does not exist: {p}")

    files = sorted(p.glob("*.jsonl")) if p.is_dir() else [p]
    if not files:
        raise FileNotFoundError(f"no .jsonl case files found in {p}")

    cases: list[Case] = []
    seen: dict[str, str] = {}
    for f in files:
        for lineno, raw in enumerate(f.read_text(encoding="utf-8").splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            where = f"{f.name}:{lineno}"
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{where}: invalid JSON: {exc}") from exc
            if not isinstance(payload, dict):
                raise ValueError(f"{where}: each line must be a JSON object")
            try:
                case = Case.from_dict(payload)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{where}: {exc}") from exc
            if case.id in seen:
                raise ValueError(f"{where}: duplicate case id {case.id!r} (first seen at {seen[case.id]})")
            seen[case.id] = where
            cases.append(case)

    if not cases:
        raise ValueError(f"no cases loaded from {p}")
    return cases
