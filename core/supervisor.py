"""Independent-task supervisor for safe multi-agent orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .background import BackgroundTaskManager, BackgroundTask
from .worktrees import WorktreeManager


@dataclass(frozen=True)
class SupervisedTask:
    id: str
    name: str
    worktree: str | None
    background_id: str


class AgentSupervisor:
    """Coordinate independent operations without sharing mutable conversations."""

    def __init__(self, workspace: Path, max_workers: int = 2) -> None:
        self.workspace = workspace.resolve()
        self.background = BackgroundTaskManager(max_workers)
        self.worktrees = WorktreeManager(self.workspace)
        self.tasks: dict[str, SupervisedTask] = {}

    def submit(self, name: str, operation: Callable[[Path], Any], *, isolated: bool = False) -> SupervisedTask:
        task_name = str(name).strip()
        if not task_name:
            raise ValueError("Supervisor görev adı boş olamaz.")
        worktree: str | None = None
        if isolated:
            worktree = self.worktrees.create(task_name)
        work_path = self.workspace / worktree if worktree else self.workspace
        background_id = self.background.submit(lambda: operation(work_path))
        task = SupervisedTask(background_id, task_name, worktree, background_id)
        self.tasks[task.id] = task
        return task

    def status(self, task_id: str) -> BackgroundTask:
        task = self.tasks.get(task_id)
        if not task:
            raise KeyError(f"Supervisor görevi bulunamadı: {task_id}")
        return self.background.get(task.background_id)

    def cancel(self, task_id: str) -> bool:
        task = self.tasks.get(task_id)
        if not task:
            raise KeyError(f"Supervisor görevi bulunamadı: {task_id}")
        return self.background.cancel(task.background_id)

    def shutdown(self) -> None:
        self.background.shutdown()
