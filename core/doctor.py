"""Offline diagnostics for a Darwin installation."""

from __future__ import annotations

import os
import importlib.util
import shutil
from dataclasses import dataclass
from pathlib import Path

from .config import Settings
from .memory import LocalMemoryStore
from .skills import SkillRegistry
from .api_catalog import PublicApiCatalog
from .tools import ToolRegistry
from .paths import api_catalog_path
from .browser import BrowserUseRunner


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
    memory_stats = memory.memory_stats()
    checks.append(Diagnostic(
        "hafıza veritabanı", (memory.root / "memory.db").is_file(),
        f"SQLite total={memory_stats['total']}, active={memory_stats['active']}, pending={memory_stats['pending']}",
    ))

    if settings.terminal_sandbox:
        available = shutil.which("bwrap") is not None
        checks.append(Diagnostic("terminal sandbox", available, "bwrap bulundu" if available else "bwrap bulunamadı"))
    else:
        checks.append(Diagnostic("terminal sandbox", True, "ayar ile devre dışı"))

    valid_skill_paths = tuple(path for path in settings.skill_paths if path.is_dir())
    registry = SkillRegistry(valid_skill_paths)
    indexed = registry.index()
    invalid_skill_paths = len(settings.skill_paths) - len(valid_skill_paths)
    checks.append(Diagnostic(
        "skills", bool(valid_skill_paths) and invalid_skill_paths == 0 and indexed > 0,
        f"{indexed} metadata, {len(valid_skill_paths)} kaynak" + (f", {invalid_skill_paths} geçersiz yol" if invalid_skill_paths else ""),
    ))

    browser_runner = None
    if settings.browser_use and importlib.util.find_spec("browser_use") is not None:
        browser_runner = BrowserUseRunner(
            "doctor-check",
            settings.api_key,
            settings.browser_allowed_domains,
            settings.browser_max_steps,
            settings.provider,
            settings.provider_base_url,
        )
    tools = ToolRegistry(
        workspace,
        lambda _summary: False,
        terminal_sandbox=settings.terminal_sandbox,
        permission_mode="read-only",
        browser_runner=browser_runner,
    )
    checks.append(Diagnostic("tools", bool(tools.declarations()), f"{len(tools.declarations())} araç"))

    web_dependencies = all(importlib.util.find_spec(name) is not None for name in ("fastapi", "uvicorn"))
    checks.append(Diagnostic("web bağımlılıkları", web_dependencies, "FastAPI/Uvicorn hazır" if web_dependencies else "FastAPI veya Uvicorn eksik"))

    if settings.browser_use:
        browser_available = importlib.util.find_spec("browser_use") is not None
        checks.append(Diagnostic("browser-use", browser_available, "browser-use hazır" if browser_available else "browser-use eksik"))

    catalog_path = api_catalog_path(settings)
    catalog = PublicApiCatalog(catalog_path)
    entries = catalog.load()
    checks.append(Diagnostic("public-apis", entries > 0, f"{entries} kayıt"))
    return tuple(checks)
