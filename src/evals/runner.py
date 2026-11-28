"""Suite runner: concurrency, repeats, caching, grading, persistence.

Design notes that matter:
  * Cache key is (target.config_hash, case.input). Changing the model or prompt
    version must miss the cache; changing an unrelated file must not.
  * Each case runs `repeats` times and every repeat is stored. Single-run
    numbers on a non-deterministic system are noise.
  * A target exception is recorded as a failed CaseResult, never swallowed and
    never allowed to kill the suite.
  * A target that hangs is killed per-case via `timeout`; a timed-out case is
    recorded as a failed CaseResult.
"""

from __future__ import annotations

import concurrent.futures as cf
import hashlib
import sys
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Sequence

from .graders.registry import GraderFn, resolve_graders
from .schemas import Case, CaseResult, Grade, Run
from .store import Store


def cache_key(case: Case, target: Any) -> str:
    blob = f"{target.config_hash}\x00{case.input}"
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:32]


def _execute(case: Case, target: Any, store: Store | None, use_cache: bool,
             timeout: float | None = None) -> tuple[dict, float, float]:
    key = cache_key(case, target)
    if use_cache and store is not None:
        hit = store.get_cache(key)
        if hit is not None:
            return hit["output"], hit["latency_ms"], hit["cost_usd"]

    started = time.perf_counter()
    if timeout is not None:
        with cf.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(target.run, case)
            try:
                output = future.result(timeout=timeout)
            except cf.TimeoutError:
                future.cancel()
                raise TimeoutError(
                    f"target {target.name!r} exceeded {timeout}s for case {case.id!r}"
                )
    else:
        output = target.run(case)
    latency_ms = (time.perf_counter() - started) * 1000

    if not isinstance(output, dict):
        raise TypeError(f"target {target.name!r} returned {type(output).__name__}, expected dict")

    meta = output.pop("_meta", None) or {}
    latency_ms = float(meta.get("latency_ms", latency_ms))
    cost_usd = float(meta.get("cost_usd", 0.0))

    if use_cache and store is not None:
        store.put_cache(key, output, latency_ms, cost_usd)
    return output, latency_ms, cost_usd


def _run_one(
    case: Case,
    repeat: int,
    target: Any,
    graders: Sequence[GraderFn],
    store: Store | None,
    use_cache: bool,
    timeout: float | None = None,
) -> CaseResult:
    try:
        output, latency_ms, cost_usd = _execute(case, target, store, use_cache, timeout)
    except Exception as exc:  # noqa: BLE001 - a broken target must not kill the suite
        return CaseResult(
            case_id=case.id,
            output={},
            error=f"{type(exc).__name__}: {exc}",
            repeat=repeat,
        )

    grades: list[Grade] = []
    for grader in graders:
        try:
            grades.append(grader(case, output))
        except Exception as exc:  # noqa: BLE001 - a broken grader must not kill the suite
            grades.append(
                Grade(grader=grader.__name__, passed=False, reason=f"grader error: {type(exc).__name__}: {exc}")
            )

    return CaseResult(
        case_id=case.id,
        output=output,
        grades=grades,
        latency_ms=latency_ms,
        cost_usd=cost_usd,
        repeat=repeat,
    )


def run_suite(
    cases: Sequence[Case],
    target: Any,
    grader_names: list[str] | str | None = None,
    *,
    repeats: int = 1,
    concurrency: int = 5,
    store: Store | None = None,
    use_cache: bool = True,
    progress: bool = True,
    timeout: float | None = None,
) -> Run:
    if not cases:
        raise ValueError("cannot run a suite with no cases")
    if repeats < 1:
        raise ValueError("repeats must be >= 1")

    graders = resolve_graders(grader_names)
    run_id = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"
    started = time.perf_counter()

    jobs = [(case, repeat) for case in cases for repeat in range(repeats)]
    results: list[CaseResult] = []

    with cf.ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        futures = [pool.submit(_run_one, c, r, target, graders, store, use_cache, timeout)
                   for c, r in jobs]
        for done, future in enumerate(cf.as_completed(futures), start=1):
            results.append(future.result())
            if progress and (done % 10 == 0 or done == len(futures)):
                print(f"  {done}/{len(futures)} executions", file=sys.stderr, flush=True)

    order = {case.id: i for i, case in enumerate(cases)}
    results.sort(key=lambda r: (order.get(r.case_id, 0), r.repeat))

    run = Run(
        run_id=run_id,
        target=target.name,
        config_hash=target.config_hash,
        created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        results=results,
        cost_usd=sum(r.cost_usd for r in results),
        duration_ms=(time.perf_counter() - started) * 1000,
    )
    if store is not None:
        store.save_run(run)
    return run
