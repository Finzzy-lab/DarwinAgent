"""Centralized workspace-relative integration paths."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class _SettingsLike(Protocol):
    workspace: Path
    api_catalog_path: Path | None


def api_catalog_path(settings: _SettingsLike) -> Path:
    """Use explicit configuration, otherwise a workspace-local catalog."""
    return settings.api_catalog_path or (settings.workspace / "public-apis" / "README.md")
