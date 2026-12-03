"""Bounded background task primitives for headless and future UI clients."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Lock
from typing import Any, Callable
from uuid import uuid4


@dataclass
class BackgroundTask:
    id: str
    status: str
    created_at: str
    result: Any = None
    error: str = ""


class BackgroundTaskManager:
    """Run independent jobs without sharing mutable Agent conversations."""

    def __init__(self, max_workers: int = 2) -> None:
        self.executor = ThreadPoolExecutor(max_workers=max(1, min(int(max_workers), 8)), thread_name_prefix="darwin-task")
        self._lock = Lock()
        self._tasks: dict[str, BackgroundTask] = {}
        self._futures: dict[str, Future[Any]] = {}
        self._closed = False

    def submit(self, operation: Callable[[], Any]) -> str:
        task_id = str(uuid4())
        task = BackgroundTask(task_id, "queued", datetime.now(timezone.utc).isoformat())

        def run() -> Any:
            with self._lock:
                self._tasks[task_id].status = "running"
            try:
                result = operation()
                with self._lock:
                    self._tasks[task_id].status = "completed"
                    self._tasks[task_id].result = result
                return result
            except Exception as exc:
                with self._lock:
                    self._tasks[task_id].status = "failed"
                    self._tasks[task_id].error = str(exc)
                raise

        with self._lock:
            if self._closed:
                raise RuntimeError("BackgroundTaskManager kapalı; yeni görev gönderilemez.")
            self._tasks[task_id] = task
            try:
                self._futures[task_id] = self.executor.submit(run)
            except Exception:
                self._tasks.pop(task_id, None)
                raise
        return task_id

    def get(self, task_id: str) -> BackgroundTask:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                raise KeyError(f"Background görev bulunamadı: {task_id}")
            return BackgroundTask(task.id, task.status, task.created_at, task.result, task.error)

    def cancel(self, task_id: str) -> bool:
        with self._lock:
            future = self._futures.get(task_id)
            if not future:
                raise KeyError(f"Background görev bulunamadı: {task_id}")
            cancelled = future.cancel()
            if cancelled:
                self._tasks[task_id].status = "cancelled"
        return cancelled

    def shutdown(self, wait: bool = True) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self.executor.shutdown(wait=wait, cancel_futures=True)
