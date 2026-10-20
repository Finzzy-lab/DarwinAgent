"""Local Git worktree isolation for parallel or long-running Darwin tasks."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path


class WorktreeManager:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()
        self.root = self.workspace / ".darwin" / "worktrees"

    def create(self, name: str, base: str = "HEAD") -> str:
        if not (self.workspace / ".git").exists():
            raise RuntimeError("Worktree için aktif klasör Git deposu olmalıdır.")
        slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(name).strip()).strip(".-")[:60]
        if not slug:
            raise ValueError("Worktree adı geçersiz.")
        target = (self.root / slug).resolve()
        target.relative_to(self.root.resolve())
        if target.exists():
            raise FileExistsError(f"Worktree zaten var: {slug}")
        self.root.mkdir(parents=True, exist_ok=True)
        branch = f"darwin/{slug}"
        completed = subprocess.run(
            ["git", "worktree", "add", "-b", branch, str(target), base],
            cwd=self.workspace, text=True, capture_output=True, timeout=60, check=False,
        )
        if completed.returncode != 0:
            raise RuntimeError((completed.stderr or completed.stdout).strip()[-4000:])
        return str(target.relative_to(self.workspace))

    def remove(self, name: str, delete_branch: bool = False) -> str:
        slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(name).strip()).strip(".-")[:60]
        target = (self.root / slug).resolve()
        target.relative_to(self.root.resolve())
        if not target.is_dir():
            raise FileNotFoundError(f"Worktree bulunamadı: {slug}")
        args = ["git", "worktree", "remove"]
        if delete_branch:
            args.append("--force")
        args.append(str(target))
        completed = subprocess.run(args, cwd=self.workspace, text=True, capture_output=True, timeout=60, check=False)
        if completed.returncode != 0:
            raise RuntimeError((completed.stderr or completed.stdout).strip()[-4000:])
        if delete_branch:
            subprocess.run(["git", "branch", "-D", f"darwin/{slug}"], cwd=self.workspace, text=True, capture_output=True, timeout=30, check=False)
        return f"Worktree kaldırıldı: {slug}"

    def list(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(item.name for item in self.root.iterdir() if item.is_dir())
