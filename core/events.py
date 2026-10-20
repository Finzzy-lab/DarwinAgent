"""UI-independent events emitted by the Darwin agent loop."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class AgentEvent:
    kind: str
    data: dict[str, Any]


EventSink = Callable[[AgentEvent], None]
