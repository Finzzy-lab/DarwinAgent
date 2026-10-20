"""Offline diagnostics for a Darwin installation."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .config import Settings
from .memory import LocalMemoryStore
from .skills import SkillRegistry
from .api_catalog import PublicApiCatalog


@dataclass(frozen=True)
class Diagnostic:
    name: str
    ok: bool
    detail: str


def run_doctor(settings: Settings) -> tuple[Diagnostic, ...]:
    """Run local checks only; this function never contacts a provider."""
    checks: list[Diagnostic] = []
    workspace = settings.workspace
    checks.append(Diagnostic("workspace", workspace.is_dir(), str(workspace)))

    env_path = workspace / ".env"
    if env_path.exists() and os.name == "posix":
        mode = env_path.stat().st_mode & 0o777
        checks.append(Diagnostic(".env izinleri", mode == 0o600, f"{mode:04o} (beklenen 0600)"))
    else:
        checks.append(Diagnostic(".env", env_path.exists(), "bulundu" if env_path.exists() else "bulunamadı"))

    memory = LocalMemoryStore(workspace / ".darwin" / "memory")
    if os.name == "posix":
        modes = [memory.root.parent.stat().st_mode & 0o777, memory.root.stat().st_mode & 0o777]
        checks.append(Diagnostic("hafıza izinleri", modes == [0o700, 0o700], f".darwin={modes[0]:04o}, memory={modes[1]:04o}"))
    else:
        checks.append(Diagnostic("hafıza", memory.root.is_dir(), str(memory.root)))

    if settings.terminal_sandbox:
        available = shutil.which("bwrap") is not None
        checks.append(Diagnostic("terminal sandbox", available, "bwrap bulundu" if available else "bwrap bulunamadı"))
    else:
        checks.append(Diagnostic("terminal sandbox", True, "ayar ile devre dışı"))

    registry = SkillRegistry(settings.skill_paths)
    indexed = registry.index()
    checks.append(Diagnostic("skills", bool(settings.skill_paths), f"{indexed} metadata, {len(settings.skill_paths)} kaynak"))

    catalog_path = settings.api_catalog_path or Path(__file__).resolve().parents[2] / "Github" / "public-apis" / "README.md"
    catalog = PublicApiCatalog(catalog_path)
    entries = catalog.load()
    checks.append(Diagnostic("public-apis", entries > 0, f"{entries} kayıt"))
    return tuple(checks)
