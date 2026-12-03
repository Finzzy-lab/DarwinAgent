"""Core runtime facade shared by CLI and future interfaces."""

from __future__ import annotations

import json
import os
import tempfile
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
from .memory_curator import MemoryCurator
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
from .paths import api_catalog_path, private_workspace_root


class DarwinRuntime:
    """Assemble the engine without exposing construction details to a UI."""

    def __init__(self, settings: Settings, client: Provider, model: str, approve: Approval, event_sink: EventSink | None = None) -> None:
        self.settings = settings
        self.client = client
        self.model = model
        private_root = private_workspace_root(settings.workspace)
        self.skill_registry = SkillRegistry(settings.skill_paths)
        self.skill_registry.index()
        self.memory = LocalMemoryStore(private_root / "memory")
        self._memory_mode_path = private_root / "memory_mode.json"
        memory_mode = self._load_memory_mode(settings.memory_mode)
        self.memory_curator = MemoryCurator(self.memory.repository) if self.memory.repository is not None else None
        self.plan_store = TaskPlanStore(private_root)
        self.sessions = SessionStore(settings.workspace)
        self.profile = UserProfile(
            private_root / "profile", settings.workspace,
            repository=self.memory.repository,
        )
        self.evaluations = EvaluationStore(private_root / "evaluations")
        self.experiments = ExperimentStore(private_root / "experiments")
        self.suggestions = SuggestionStore(private_root)
        self.learning = LearningEngine(self.profile, settings.workspace, self.suggestions)
        self.background = BackgroundTaskManager()
        self.supervisor = AgentSupervisor(settings.workspace)
        self._closed = False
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
            self.memory_curator,
            self.background,
            memory_mode,
            settings.memory_curator,
        )

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("DarwinRuntime kapalı; yeni işlem başlatılamaz.")

    def _load_memory_mode(self, default: str) -> str:
        try:
            payload = json.loads(self._memory_mode_path.read_text(encoding="utf-8"))
            value = str(payload.get("memory_mode", "")).strip().lower()
            if value in {"full", "reference-only", "disabled"}:
                return value
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
        return default if default in {"full", "reference-only", "temporary", "disabled"} else "full"

    def _persist_memory_mode(self, mode: str) -> None:
        self._memory_mode_path.parent.mkdir(parents=True, exist_ok=True)
        temporary: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self._memory_mode_path.parent,
                prefix=".memory-mode.", delete=False,
            ) as stream:
                temporary = stream.name
                json.dump({"version": 1, "memory_mode": mode}, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self._memory_mode_path)
            temporary = None
            if os.name == "posix":
                self._memory_mode_path.chmod(0o600)
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def set_model(self, model: str) -> None:
        self._ensure_open()
        model = validate_model_id(model)
        self.model = model
        self.agent.model = model
        self.agent.model_router.set_default(model)
        if self.tools.browser_runner:
            self.tools.browser_runner.model = model

    def set_memory_mode(self, mode: str) -> dict[str, str]:
        """Change memory personalization for the current runtime session."""
        self._ensure_open()
        value = str(mode).strip().lower()
        if value not in {"full", "reference-only", "temporary", "disabled"}:
            raise ValueError("Geçersiz memory modu")
        self.agent.memory_mode = value
        if value != "temporary":
            self._persist_memory_mode(value)
        return {"memory_mode": value}

    def memory_settings(self) -> dict[str, object]:
        self._ensure_open()
        return {
            "memory_mode": self.agent.memory_mode,
            "curator_enabled": bool(self.agent.enable_memory_curator),
            "persistent": self.agent.memory_mode != "temporary",
        }

    def analyze_task(self, prompt: str) -> Decision:
        """Return the deterministic decision without contacting the provider."""
        self._ensure_open()
        return self.agent.decision_engine.analyze(prompt)

    def run_task(self, prompt: str) -> str:
        """Run one user task through the core agent loop."""
        self._ensure_open()
        return self.agent.run(prompt)

    def cancel_task(self) -> None:
        """Request cooperative cancellation of the active agent turn."""
        self.agent.request_cancel()

    def close(self) -> None:
        """Release background workers and local persistence resources."""
        if self._closed:
            return
        self._closed = True
        self.supervisor.shutdown()
        self.background.shutdown()
        self.memory.close()

    def __enter__(self) -> "DarwinRuntime":
        return self

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        self.close()

    def reset_section(self) -> None:
        self._ensure_open()
        self.agent.reset_session()

    def reload_integrations(self) -> tuple[int, int]:
        """Refresh local skill and API catalog indexes without resetting chat."""
        self._ensure_open()
        skill_count = self.skill_registry.index()
        api_count = self.api_catalog.load()
        return skill_count, api_count

    def list_suggestions(self) -> list[dict[str, object]]:
        """Return pending user-controlled memory/skill candidates."""
        self._ensure_open()
        from dataclasses import asdict
        return [asdict(item) for item in self.suggestions.pending()]

    def approve_suggestion(self, suggestion_id: str) -> dict[str, object]:
        """Approve a candidate; only memory candidates are applied immediately."""
        self._ensure_open()
        item = self.suggestions.approve(suggestion_id)
        if item.kind == "memory" and "=" in item.value:
            key, value = item.value.split("=", 1)
            self.profile.upsert(key.strip(), value.split("\n", 1)[0].strip(), source="user-approved-suggestion", confirm=True)
        return {"id": item.id, "kind": item.kind, "status": item.status}

    def reject_suggestion(self, suggestion_id: str) -> dict[str, object]:
        self._ensure_open()
        item = self.suggestions.reject(suggestion_id)
        return {"id": item.id, "kind": item.kind, "status": item.status}

    # Shared memory service facade for CLI, Web, MCP, and SDK integrations.
    def _authorize_memory_mutation(self, action: str, target: str) -> None:
        """Apply the same local approval boundary used by side-effect tools."""
        self._ensure_open()
        if self.settings.permission_mode == "read-only":
            raise PermissionError("Darwin salt-okuma modunda memory değişikliği reddedildi.")
        session_id = self.agent.session_id
        authorizer = self.tools.authorizer
        if authorizer is not None:
            ticket = self.tools._section_tickets.get(session_id, "")
            if not ticket or not authorizer.verify(ticket, session_id, "memory_write"):
                raise PermissionError("Memory işlemi için geçerli section yetkilendirme bileti gerekli.")
            return
        if not self.tools.approve(f"memory:{action}({target})"):
            raise PermissionError("Kullanıcı memory işlemini reddetti.")

    def list_memory_proposals(self) -> list[dict[str, object]]:
        self._ensure_open()
        from dataclasses import asdict
        return [asdict(item) for item in self.memory.list_proposals()]

    def get_memory_proposal(self, proposal_id: str) -> dict[str, object]:
        self._ensure_open()
        from dataclasses import asdict
        return asdict(self.memory.get_proposal(proposal_id))

    def approve_memory_proposal(self, proposal_id: str) -> dict[str, object]:
        self._ensure_open()
        from dataclasses import asdict
        self._authorize_memory_mutation("approve", proposal_id)
        return asdict(self.memory.approve_proposal(proposal_id))

    def reject_memory_proposal(self, proposal_id: str) -> dict[str, object]:
        self._ensure_open()
        self._authorize_memory_mutation("reject", proposal_id)
        self.memory.reject_proposal(proposal_id)
        return {"id": str(proposal_id), "status": "rejected"}

    def search_memory(self, query: str, **kwargs: object) -> list[dict[str, object]]:
        self._ensure_open()
        from dataclasses import asdict
        return [asdict(item) for item in self.memory.search_memory(query, **kwargs)]

    def conversation_memory_context(self, query: str, **kwargs: object) -> str:
        self._ensure_open()
        return self.memory.conversation_context(query, **kwargs)

    def inspect_memory(self, memory_id: str) -> dict[str, object]:
        self._ensure_open()
        from dataclasses import asdict
        return asdict(self.memory.inspect(memory_id))

    def list_memories(self, **kwargs: object) -> list[dict[str, object]]:
        self._ensure_open()
        from dataclasses import asdict
        return [asdict(item) for item in self.memory.list_memories(**kwargs)]

    def update_memory(self, memory_id: str, *, title: str | None = None,
                      content: str | None = None) -> dict[str, object]:
        self._ensure_open()
        from dataclasses import asdict
        self._authorize_memory_mutation("update", memory_id)
        return asdict(self.memory.update_memory(memory_id, title=title, content=content))

    def suppress_memory(self, memory_id: str, *, reason: str = "user") -> dict[str, object]:
        self._ensure_open()
        from dataclasses import asdict
        self._authorize_memory_mutation("suppress", memory_id)
        return asdict(self.memory.suppress(memory_id, reason=reason))

    def unsuppress_memory(self, memory_id: str) -> dict[str, object]:
        self._ensure_open()
        from dataclasses import asdict
        self._authorize_memory_mutation("unsuppress", memory_id)
        return asdict(self.memory.unsuppress(memory_id))

    def forget_memory(self, memory_id: str) -> dict[str, object]:
        self._ensure_open()
        from dataclasses import asdict
        self._authorize_memory_mutation("forget", memory_id)
        return asdict(self.memory.forget(memory_id))

    def restore_memory(self, memory_id: str) -> dict[str, object]:
        self._ensure_open()
        from dataclasses import asdict
        self._authorize_memory_mutation("restore", memory_id)
        return asdict(self.memory.restore(memory_id))

    def memory_history(self, memory_id: str) -> dict[str, object]:
        self._ensure_open()
        return self.memory.memory_history(memory_id)

    def memory_stats(self) -> dict[str, int]:
        self._ensure_open()
        return self.memory.memory_stats()

    def memory_summary(self, *, limit: int = 40) -> dict[str, object]:
        self._ensure_open()
        return self.memory.memory_summary(limit=limit)

    def index_memory_embeddings(self, *, model_name: str, dimension: int, vector_version: str = "1") -> int:
        self._ensure_open()
        if self.memory.embedding_index is None:
            return 0
        self.memory.embedding_index.model_name = model_name
        if not self.memory.embedding_index.available:
            return 0
        return self.memory.index_memory_embeddings(vector_version=vector_version)

    def migrate_memory(self) -> dict[str, int]:
        self._ensure_open()
        self._authorize_memory_mutation("migrate", "legacy-jsonl")
        return self.memory.migrate_memory()

    def submit_memory_proposal(self, output: dict[str, object], *, source_session_id: str | None = None,
                                source_record_ids: tuple[str, ...] = ()) -> dict[str, object]:
        self._ensure_open()
        from dataclasses import asdict
        if self.memory_curator is None:
            raise RuntimeError("SQLite memory repository kullanılamıyor; proposal işlemi ertelendi.")
        return asdict(self.memory_curator.submit(output, source_session_id=source_session_id,
                                                 source_record_ids=source_record_ids))

    def export_memory(self, target: str, *, encryption_key: str | bytes | None = None,
                      include_archived: bool = False) -> str:
        self._ensure_open()
        self._authorize_memory_mutation("export", target)
        return str(self.memory.export_memory(Path(target), encryption_key=encryption_key,
                                             include_archived=include_archived))

    def import_memory(self, source: str, *, encryption_key: str | bytes | None = None) -> dict[str, int]:
        self._ensure_open()
        self._authorize_memory_mutation("import", source)
        return self.memory.import_memory(Path(source), encryption_key=encryption_key)
