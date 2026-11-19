"""Deterministic, local task plans for the Darwin execution harness."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


VALID_STATUSES = {"pending", "running", "completed", "completed_with_errors", "failed"}


@dataclass
class PlanStep:
    id: str
    title: str
    status: str = "pending"
    tool: str | None = None
    detail: str = ""
    depends_on: tuple[str, ...] = ()
    attempts: int = 0
    observations: list[str] = field(default_factory=list)
    verified: bool = False


@dataclass
class TaskPlan:
    id: str
    session_id: str
    request: str
    steps: list[PlanStep] = field(default_factory=list)
    status: str = "running"
    created_at: str = ""
    updated_at: str = ""

    def __post_init__(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.created_at = self.created_at or now
        self.updated_at = self.updated_at or now

    def update_step(self, step_id: str, status: str, detail: str = "") -> None:
        if status not in VALID_STATUSES:
            raise ValueError(f"Geçersiz plan adımı durumu: {status}")
        for step in self.steps:
            if step.id == step_id:
                step.status = status
                if status == "running":
                    step.attempts += 1
                if detail:
                    step.detail = str(detail)[:500]
                    step.observations.append(step.detail)
                    step.observations = step.observations[-5:]
                self.updated_at = datetime.now(timezone.utc).isoformat()
                return
        raise KeyError(f"Plan adımı bulunamadı: {step_id}")

    def add_step(self, title: str, *, tool: str | None = None, depends_on: tuple[str, ...] = (), step_id: str | None = None) -> PlanStep:
        """Add a dynamically discovered task without replacing the plan."""
        step = PlanStep(step_id or f"dynamic-{len(self.steps) + 1}", title, tool=tool, depends_on=depends_on)
        self.steps.append(step)
        self.updated_at = datetime.now(timezone.utc).isoformat()
        return step

    def ready_steps(self) -> tuple[PlanStep, ...]:
        completed = {step.id for step in self.steps if step.status == "completed"}
        return tuple(
            step for step in self.steps
            if step.status == "pending" and set(step.depends_on).issubset(completed)
        )

    def add_observation(self, text: str, *, step_id: str | None = None) -> None:
        value = str(text).strip()[:500]
        if not value:
            return
        target = next((step for step in self.steps if step.id == step_id), None) if step_id else None
        if target is not None:
            target.observations.append(value)
            target.observations = target.observations[-5:]
        self.updated_at = datetime.now(timezone.utc).isoformat()

    def replan_after_failure(self, tool: str, detail: str) -> PlanStep:
        """Create a recovery node; the model may choose a different action."""
        self.add_observation(f"{tool}: {detail}")
        recovery = self.add_step(
            f"{tool} başarısızlığını değerlendir ve alternatif yol seç",
            depends_on=(),
            step_id=f"recovery-{len(self.steps) + 1}",
        )
        self.updated_at = datetime.now(timezone.utc).isoformat()
        return recovery

    def finish(self, success: bool = True) -> None:
        self.status = "completed_with_errors" if success and any(step.status == "failed" for step in self.steps) else ("completed" if success else "failed")
        self.updated_at = datetime.now(timezone.utc).isoformat()

    def display_lines(self) -> list[str]:
        marker = {"pending": "○", "running": "→", "completed": "✓", "completed_with_errors": "!", "failed": "!"}
        return [f"{marker.get(step.status, '?')} {step.title}" for step in self.steps]


class TaskPlanStore:
    """Persist only the latest bounded plan inside Darwin's private directory."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            try:
                self.root.chmod(0o700)
            except OSError:
                pass
        self.path = self.root / "task_plan.json"

    def save(self, plan: TaskPlan) -> None:
        payload = json.dumps(asdict(plan), ensure_ascii=False, indent=2)
        temporary: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.root, prefix=".task_plan.", delete=False
            ) as stream:
                temporary = stream.name
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            temporary = None
            if os.name == "posix":
                self.path.chmod(0o600)
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def load(self) -> TaskPlan | None:
        if not self.path.exists():
            return None
        try:
            data: dict[str, Any] = json.loads(self.path.read_text(encoding="utf-8"))
            steps = [
                PlanStep(
                    id=str(item["id"]),
                    title=str(item["title"]),
                    status=str(item.get("status", "pending")),
                    tool=item.get("tool"),
                    detail=str(item.get("detail", "")),
                    depends_on=tuple(item.get("depends_on", ())),
                    attempts=int(item.get("attempts", 0)),
                    observations=list(item.get("observations", [])),
                    verified=bool(item.get("verified", False)),
                )
                for item in data.get("steps", [])
            ]
            return TaskPlan(
                id=str(data["id"]),
                session_id=str(data["session_id"]),
                request=str(data.get("request", "")),
                steps=steps,
                status=str(data.get("status", "failed")),
                created_at=str(data.get("created_at", "")),
                updated_at=str(data.get("updated_at", "")),
            )
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            return None

    @staticmethod
    def from_decision(session_id: str, request: str, decision: Any) -> TaskPlan:
        selected = tuple(decision.selected_tools)
        steps: list[PlanStep] = []
        if "list_files" in selected:
            steps.append(PlanStep("inspect-tree", "Proje yapısını incele", tool="list_files"))
        if "read_file" in selected:
            steps.append(PlanStep("read-context", "Gerekli dosya bağlamını oku", tool="read_file"))
        if "search_files" in selected:
            steps.append(PlanStep("search-context", "Dosya içinde ilgili ifadeleri ara", tool="search_files"))
        if "edit_file" in selected or "write_file" in selected:
            steps.append(PlanStep("change-files", "Dosya değişikliklerini uygula", tool="edit_file" if "edit_file" in selected else "write_file"))
        if "run_terminal" in selected:
            steps.append(PlanStep("verify", "Test veya doğrulama komutlarını çalıştır", tool="run_terminal"))
        if "browser_task" in selected:
            steps.append(PlanStep("browser", "İzin verilen web görevini yürüt", tool="browser_task"))
        if "create_graph" in selected:
            steps.append(PlanStep("graphy", "Graphy grafiğini oluştur", tool="create_graph"))
        if "create_worktree" in selected:
            steps.append(PlanStep("isolate", "Paralel görev için Git worktree oluştur", tool="create_worktree"))
        if "remove_worktree" in selected:
            steps.append(PlanStep("cleanup-worktree", "İş bitince izole worktree'yi temizle", tool="remove_worktree"))
        if "create_branch" in selected:
            steps.append(PlanStep("branch", "Yerel Git branch'i oluştur", tool="create_branch"))
        if "commit_changes" in selected:
            steps.append(PlanStep("commit", "Değişiklikleri yerel commit olarak kaydet", tool="commit_changes"))
        if not steps:
            steps.append(PlanStep("answer", "İsteği yanıtla"))
        return TaskPlan(str(uuid4()), session_id, str(request)[:4000], steps)
