"""Centralized workspace-relative integration paths."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol


class _SettingsLike(Protocol):
    workspace: Path
    api_catalog_path: Path | None


def api_catalog_path(settings: _SettingsLike) -> Path:
    """Use explicit configuration, otherwise a workspace-local catalog."""
    return settings.api_catalog_path or (settings.workspace / "public-apis" / "README.md")


def private_workspace_root(workspace: Path) -> Path:
    """Return Darwin's private root without following a workspace symlink."""
    resolved_workspace = workspace.resolve()
    root = resolved_workspace / ".darwin"
    if root.is_symlink():
        raise ValueError("Darwin private workspace kökü symlink olamaz.")
    root.mkdir(parents=True, exist_ok=True)
    if root.is_symlink():
        raise ValueError("Darwin private workspace kökü symlink olamaz.")
    if os.name == "posix":
        root.chmod(0o700)
    return root
