"""Target protocol + a base class that handles config hashing.

The harness only requires: .name, .config_hash, .run(case) -> dict.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol, runtime_checkable

from ..schemas import Case


@runtime_checkable
class Target(Protocol):
    name: str

    @property
    def config_hash(self) -> str: ...

    def run(self, case: Case) -> dict[str, Any]: ...


class BaseTarget:
    """Subclass this. Pass every knob that changes behaviour to super().__init__().

    config_hash is derived from name + config, so bumping prompt_version/model
    automatically invalidates the cache. Do not hand-manage cache keys.
    """

    name = "base"

    def __init__(self, **config: Any) -> None:
        self.config = config

    @property
    def config_hash(self) -> str:
        blob = json.dumps(
            {"name": self.name, "config": self.config},
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]

    def run(self, case: Case) -> dict[str, Any]:
        raise NotImplementedError(f"{type(self).__name__}.run() is not implemented")
