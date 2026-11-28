"""Template: wire your real agent in here.

The only requirement is that run() returns a dict whose keys match what your
graders read. Add every behaviour-changing knob to super().__init__() so the
cache invalidates when you change it.
"""

from __future__ import annotations

from typing import Any

from ..schemas import Case
from .base import BaseTarget


class TriageAgentTarget(BaseTarget):
    name = "triage"

    def __init__(self, model: str = "gpt-4o-mini", prompt_version: str = "v1") -> None:
        super().__init__(model=model, prompt_version=prompt_version)

    def run(self, case: Case) -> dict[str, Any]:
        raise NotImplementedError(
            "Wire your agent here.\n"
            "Return: category, action, reply, citations, tools_called, confidence,\n"
            "        and _meta={'cost_usd': ..., 'latency_ms': ...}"
        )

        # Sketch of the real implementation:
        #
        # from myagent import Agent
        # agent = Agent(model=self.config["model"], prompt=self.config["prompt_version"])
        # result = agent.handle(case.input)
        # return {
        #     "category": result.category,
        #     "action": result.action,
        #     "reply": result.reply,
        #     "citations": result.citations,
        #     "tools_called": result.tools_called,
        #     "confidence": result.confidence,
        #     "escalate_reason": result.escalate_reason,
        #     "_meta": {"cost_usd": result.cost_usd, "latency_ms": result.latency_ms},
        # }
