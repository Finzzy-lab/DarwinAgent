"""Core runtime facade shared by CLI and future interfaces."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from .agent import Agent
from .api_catalog import PublicApiCatalog
from .browser import BrowserUseRunner
from .config import Settings
from .config import validate_model_id
from .decision import Decision, DecisionEngine
from .events import AgentEvent, EventSink
from .memory import LocalMemoryStore
from .model_router import ModelRouter
from .provider import Provider
from .skills import SkillRegistry
from .task_plan import TaskPlanStore
from .sessions import SessionStore
from .tools import Approval, ToolRegistry
from .user_profile import UserProfile
from .learning import LearningEngine
from .evaluation import EvaluationStore
from .experiments import ExperimentStore
from .background import BackgroundTaskManager
from .supervisor import AgentSupervisor
from .suggestions import SuggestionStore
from .paths import api_catalog_path


class DarwinRuntime:
    """Assemble the engine without exposing construction details to a UI."""

    def __init__(self, settings: Settings, client: Provider, model: str, approve: Approval, event_sink: EventSink | None = None) -> None:
        self.settings = settings
        self.client = client
        self.model = model
        self.skill_registry = SkillRegistry(settings.skill_paths)
        self.skill_registry.index()
        self.memory = LocalMemoryStore(settings.workspace / ".darwin" / "memory")
        self.plan_store = TaskPlanStore(settings.workspace / ".darwin")
        self.sessions = SessionStore(settings.workspace)
        self.profile = UserProfile(settings.workspace / ".darwin" / "profile", settings.workspace)
        self.evaluations = EvaluationStore(settings.workspace / ".darwin" / "evaluations")
        self.experiments = ExperimentStore(settings.workspace / ".darwin" / "experiments")
        self.suggestions = SuggestionStore(settings.workspace / ".darwin")
        self.learning = LearningEngine(self.profile, settings.workspace, self.suggestions)
        self.background = BackgroundTaskManager()
        self.supervisor = AgentSupervisor(settings.workspace)
        self.api_catalog = PublicApiCatalog(api_catalog_path(settings))
        self.api_catalog.load()
        browser_runner = (
            BrowserUseRunner(
                model,
                settings.api_key,
                settings.browser_allowed_domains,
                settings.browser_max_steps,
                settings.provider,
                settings.provider_base_url,
                event_sink,
            )
            if settings.browser_use else None
        )
        self.tools = ToolRegistry(
            settings.workspace,
            approve,
            terminal_sandbox=settings.terminal_sandbox,
            browser_runner=browser_runner,
            permission_mode=settings.permission_mode,
        )
        self.agent = Agent(
            client,
            model,
            self.tools,
            settings.max_steps,
            settings.gemini_grounding,
            DecisionEngine(self.skill_registry, self.api_catalog, self.memory),
            self.memory,
            event_sink,
            settings.max_history_messages,
            ModelRouter(model, settings.model_routes, settings.model_fallbacks),
            self.plan_store,
            self.sessions,
            self.profile,
            self.learning,
            self.evaluations,
            self.experiments,
        )

    def set_model(self, model: str) -> None:
        model = validate_model_id(model)
        self.model = model
        self.agent.model = model
        self.agent.model_router.set_default(model)
        if self.tools.browser_runner:
            self.tools.browser_runner.model = model

    def analyze_task(self, prompt: str) -> Decision:
        """Return the deterministic decision without contacting the provider."""
        return self.agent.decision_engine.analyze(prompt)

    def run_task(self, prompt: str) -> str:
        """Run one user task through the core agent loop."""
        return self.agent.run(prompt)

    def cancel_task(self) -> None:
        """Request cooperative cancellation of the active agent turn."""
        self.agent.request_cancel()

    def reset_section(self) -> None:
        self.agent.reset_session()

    def reload_integrations(self) -> tuple[int, int]:
        """Refresh local skill and API catalog indexes without resetting chat."""
        skill_count = self.skill_registry.index()
        api_count = self.api_catalog.load()
        return skill_count, api_count

    def list_suggestions(self) -> list[dict[str, object]]:
        """Return pending user-controlled memory/skill candidates."""
        from dataclasses import asdict
        return [asdict(item) for item in self.suggestions.pending()]

    def approve_suggestion(self, suggestion_id: str) -> dict[str, object]:
        """Approve a candidate; only memory candidates are applied immediately."""
        item = self.suggestions.approve(suggestion_id)
        if item.kind == "memory" and "=" in item.value:
            key, value = item.value.split("=", 1)
            self.profile.upsert(key.strip(), value.split("\n", 1)[0].strip(), source="user-approved-suggestion", confirm=True)
        return {"id": item.id, "kind": item.kind, "status": item.status}

    def reject_suggestion(self, suggestion_id: str) -> dict[str, object]:
        item = self.suggestions.reject(suggestion_id)
        return {"id": item.id, "kind": item.kind, "status": item.status}
