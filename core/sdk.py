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
    plan_status: str = "unknown"
    success: bool = False
    steps: int = 0
    tool_calls: int = 0


class DarwinSDK:
    """Embed Darwin without depending on the interactive CLI."""

    def __init__(self, runtime: DarwinRuntime) -> None:
        self.runtime = runtime

    def close(self) -> None:
        """Release the Runtime resources owned by this SDK instance."""
        self.runtime.close()

    def cancel(self) -> None:
        """Request cooperative cancellation of the active task."""
        self.runtime.cancel_task()

    def reset_session(self) -> None:
        """Start a new session while retaining persistent local state."""
        self.runtime.reset_section()

    def resume_session(self, session_id: str) -> None:
        """Resume a previously persisted local session."""
        self.runtime.agent.resume_session(session_id)

    def __enter__(self) -> "DarwinSDK":
        return self

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        self.close()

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
        plan = self.runtime.agent.current_plan
        plan_status = plan.status if plan is not None else "unknown"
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
            plan_status=plan_status,
            success=plan_status == "completed",
            steps=len(plan.steps) if plan is not None else 0,
            tool_calls=int(getattr(self.runtime.agent, "_turn_tool_calls", 0)),
        )

    def profile(self) -> list[dict[str, Any]]:
        return self.runtime.profile.list()

    def metrics(self) -> dict[str, Any]:
        return self.runtime.evaluations.summary()

    def list_memory_proposals(self) -> list[dict[str, Any]]:
        return self.runtime.list_memory_proposals()

    def get_memory_proposal(self, proposal_id: str) -> dict[str, Any]:
        return self.runtime.get_memory_proposal(proposal_id)

    def approve_memory_proposal(self, proposal_id: str) -> dict[str, Any]:
        return self.runtime.approve_memory_proposal(proposal_id)

    def reject_memory_proposal(self, proposal_id: str) -> dict[str, Any]:
        return self.runtime.reject_memory_proposal(proposal_id)

    def search_memory(self, query: str, **kwargs: Any) -> list[dict[str, Any]]:
        return self.runtime.search_memory(query, **kwargs)

    def conversation_memory_context(self, query: str, **kwargs: Any) -> str:
        return self.runtime.conversation_memory_context(query, **kwargs)

    def memory_settings(self) -> dict[str, Any]:
        return self.runtime.memory_settings()

    def set_memory_mode(self, mode: str) -> dict[str, str]:
        return self.runtime.set_memory_mode(mode)

    def inspect_memory(self, memory_id: str) -> dict[str, Any]:
        return self.runtime.inspect_memory(memory_id)

    def list_memories(self, **kwargs: Any) -> list[dict[str, Any]]:
        return self.runtime.list_memories(**kwargs)

    def update_memory(self, memory_id: str, **kwargs: Any) -> dict[str, Any]:
        return self.runtime.update_memory(memory_id, **kwargs)

    def suppress_memory(self, memory_id: str, **kwargs: Any) -> dict[str, Any]:
        return self.runtime.suppress_memory(memory_id, **kwargs)

    def unsuppress_memory(self, memory_id: str) -> dict[str, Any]:
        return self.runtime.unsuppress_memory(memory_id)

    def forget_memory(self, memory_id: str) -> dict[str, Any]:
        return self.runtime.forget_memory(memory_id)

    def restore_memory(self, memory_id: str) -> dict[str, Any]:
        return self.runtime.restore_memory(memory_id)

    def memory_history(self, memory_id: str) -> list[dict[str, Any]]:
        return self.runtime.memory_history(memory_id)

    def memory_stats(self) -> dict[str, int]:
        return self.runtime.memory_stats()

    def memory_summary(self, **kwargs: Any) -> dict[str, Any]:
        return self.runtime.memory_summary(**kwargs)

    def migrate_memory(self) -> dict[str, int]:
        return self.runtime.migrate_memory()

    def export_memory(self, target: str, **kwargs: Any) -> str:
        return self.runtime.export_memory(target, **kwargs)

    def import_memory(self, source: str, **kwargs: Any) -> dict[str, int]:
        return self.runtime.import_memory(source, **kwargs)
