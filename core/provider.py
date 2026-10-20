"""Provider-neutral contract used by the Darwin agent loop."""

from __future__ import annotations

from typing import Any, Callable, Protocol, runtime_checkable

from .gemini import ModelInfo


@runtime_checkable
class Provider(Protocol):
    supports_grounding: bool

    def list_models(self) -> list[ModelInfo]:
        """Return models currently available from this provider."""

    def generate(
        self,
        model: str,
        contents: list[dict[str, Any]],
        declarations: list[dict[str, Any]],
        system_instruction: str | None = None,
        enable_grounding: bool = False,
    ) -> dict[str, Any]:
        """Generate a response using the common Darwin request shape."""

    def generate_stream(
        self,
        model: str,
        contents: list[dict[str, Any]],
        declarations: list[dict[str, Any]],
        system_instruction: str | None = None,
        enable_grounding: bool = False,
        on_text: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """Generate a response while emitting text deltas when supported."""
