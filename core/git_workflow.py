"""Local Git workflow primitives; network operations are intentionally excluded."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path


class GitWorkflow:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()

    def _run(self, args: list[str], timeout: int = 60) -> str:
        if not (self.workspace / ".git").exists():
            raise RuntimeError("Aktif klasör Git deposu değil.")
        completed = subprocess.run(["git", *args], cwd=self.workspace, text=True, capture_output=True, timeout=timeout, check=False)
        output = (completed.stdout + completed.stderr).strip()
        if completed.returncode != 0:
            raise RuntimeError(output[-4000:])
        return output

    def create_branch(self, name: str, start_point: str = "HEAD") -> str:
        branch = re.sub(r"[^a-zA-Z0-9._/-]+", "-", str(name).strip()).strip("./-")[:100]
        if not branch or branch.startswith("-"):
            raise ValueError("Geçersiz branch adı.")
        return self._run(["switch", "-c", branch, start_point])

    def commit(self, message: str, paths: list[str] | None = None) -> str:
        message = str(message).strip()
        if not message or len(message) > 200:
            raise ValueError("Commit mesajı 1-200 karakter olmalıdır.")
        selected = paths or ["."]
        for path in selected:
            candidate = (self.workspace / path).resolve()
            candidate.relative_to(self.workspace)
        self._run(["add", "--", *selected])
        return self._run(["commit", "-m", message])

    def log(self, limit: int = 20) -> str:
        return self._run(["log", f"-{max(1, min(int(limit), 100))}", "--oneline", "--decorate"])

    def create_pull_request(self, title: str, body: str = "", base: str = "main", head: str = "") -> str:
        """Create a PR through the authenticated gh CLI; never pushes silently."""
        if not shutil.which("gh"):
            raise RuntimeError("Pull request için gh CLI bulunamadı.")
        title = str(title).strip()[:200]
        body = str(body).strip()[:10_000]
        if not title:
            raise ValueError("Pull request başlığı boş olamaz.")
        args = ["gh", "pr", "create", "--title", title, "--body", body, "--base", str(base)]
        if head:
            args.extend(("--head", str(head)))
        completed = subprocess.run(args, cwd=self.workspace, text=True, capture_output=True, timeout=120, check=False)
        output = (completed.stdout + completed.stderr).strip()
        if completed.returncode != 0:
            raise RuntimeError(output[-4000:])
        return output
