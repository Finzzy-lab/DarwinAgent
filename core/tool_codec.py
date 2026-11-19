"""Shared tool-call argument normalization and stable approval fingerprints."""

from __future__ import annotations

import json
from typing import Any


def normalize_arguments(value: Any) -> tuple[dict[str, Any] | None, str | None]:
    if isinstance(value, dict):
        return value, None
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError as exc:
            return None, f"Tool argümanları geçerli JSON değil: {exc.msg}."
        if isinstance(decoded, dict):
            return decoded, None
    return None, "Tool argümanları JSON object olmalıdır."


def argument_fingerprint(name: str, arguments: Any) -> str:
    """Stable key: approving one exact call never approves another call."""
    encoded = json.dumps(arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return f"{name}:{encoded}"
