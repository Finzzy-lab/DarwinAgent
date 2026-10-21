"""Thread-safe event fan-out for CLI and web session consumers."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import json
from pathlib import Path
import queue
import threading
from typing import Any, Callable

from .events import AgentEvent


class EventSubscription:
    def __init__(self, bus: "EventBus", subscriber: queue.Queue[dict[str, Any]]) -> None:
        self._bus = bus
        self.queue = subscriber
        self._closed = False

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._bus.unsubscribe(self.queue)

    def __enter__(self) -> "EventSubscription":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class EventBus:
    """Preserve one session's event order while supporting many consumers."""

    def __init__(self, session_id: str, max_events: int = 1000, log_path: Path | None = None) -> None:
        self.session_id = session_id
        self.log_path = log_path
        self._events: deque[dict[str, Any]] = deque(maxlen=max(1, max_events))
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()
        self._sinks: list[Callable[[AgentEvent], None]] = []
        self._next_id = 0
        self._lock = threading.RLock()

    def add_sink(self, sink: Callable[[AgentEvent], None]) -> None:
        with self._lock:
            self._sinks.append(sink)

    def set_session(self, session_id: str, log_path: Path | None = None) -> None:
        with self._lock:
            self.session_id = session_id
            if log_path is not None:
                self.log_path = log_path

    def emit(self, event: AgentEvent) -> dict[str, Any]:
        with self._lock:
            self._next_id += 1
            envelope = {
                "id": self._next_id,
                "session_id": self.session_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "kind": event.kind,
                "data": dict(event.data or {}),
            }
            self._events.append(envelope)
            if self.log_path is not None:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.log_path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(envelope, ensure_ascii=False, default=str) + "\n")
            subscribers = tuple(self._subscribers)
            sinks = tuple(self._sinks)
        for sink in sinks:
            sink(event)
        for subscriber in subscribers:
            try:
                subscriber.put_nowait(envelope)
            except queue.Full:
                # A slow browser must not block the agent loop.
                try:
                    subscriber.get_nowait()
                    subscriber.put_nowait(envelope)
                except queue.Empty:
                    pass
        return envelope

    def emit_from_dict(self, kind: str, data: dict[str, Any]) -> dict[str, Any]:
        return self.emit(AgentEvent(kind, data))

    def replay(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(item) for item in self._events]

    def subscribe(self, max_queue: int = 256) -> EventSubscription:
        subscriber: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=max(1, max_queue))
        with self._lock:
            self._subscribers.add(subscriber)
        return EventSubscription(self, subscriber)

    def subscribe_with_replay(self, max_queue: int = 256) -> tuple[EventSubscription, list[dict[str, Any]]]:
        """Subscribe and snapshot the replay buffer atomically.

        Consumers can send the snapshot after subscribing without creating a
        gap in which an event emitted by another thread would be lost.
        """
        subscriber: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=max(1, max_queue))
        with self._lock:
            replay = [dict(item) for item in self._events]
            self._subscribers.add(subscriber)
        return EventSubscription(self, subscriber), replay

    def unsubscribe(self, subscriber: queue.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.discard(subscriber)
