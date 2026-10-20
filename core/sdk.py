"""Small headless SDK around DarwinRuntime for CI and host applications."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .runtime import DarwinRuntime


@dataclass
class RunResult:
    answer: str
    session_id: str
    model: str
    decision: dict[str, Any]


class DarwinSDK:
    """Embed Darwin without depending on the interactive CLI."""

    def __init__(self, runtime: DarwinRuntime) -> None:
        self.runtime = runtime

    def analyze(self, prompt: str) -> dict[str, Any]:
        decision = self.runtime.analyze_task(prompt)
        return {
            "task_type": decision.task_type,
            "mode": decision.mode,
            "risk_level": decision.risk_level,
            "selected_tools": list(decision.selected_tools),
            "confidence": decision.confidence,
            "network_access": decision.network_access,
            "sandbox_required": decision.sandbox_required,
        }

    def run(self, prompt: str) -> RunResult:
        answer = self.runtime.run_task(prompt)
        decision = self.runtime.agent.last_decision
        return RunResult(
            answer=answer,
            session_id=self.runtime.agent.session_id,
            model=self.runtime.agent._active_model,
            decision=self.analyze(prompt) if decision is None else {
                "task_type": decision.task_type,
                "mode": decision.mode,
                "risk_level": decision.risk_level,
                "selected_tools": list(decision.selected_tools),
            },
        )

    def profile(self) -> list[dict[str, Any]]:
        return self.runtime.profile.list()

    def metrics(self) -> dict[str, Any]:
        return self.runtime.evaluations.summary()
