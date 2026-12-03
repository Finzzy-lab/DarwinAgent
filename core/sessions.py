"""Private local session persistence for resume/continue workflows."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .paths import private_workspace_root


class SessionStore:
    MAX_SESSIONS = 100
    MAX_MESSAGES = 200
    MAX_BYTES = 4_000_000

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace.resolve()
        self.root = private_workspace_root(self.workspace) / "sessions"

    def _ensure_root(self) -> None:
        if self.root.exists() and self.root.is_symlink():
            raise ValueError("Session dizini symlink olamaz.")
        self.root.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            self.root.chmod(0o700)

    def save(self, session_id: str, model: str, contents: list[dict[str, Any]], plan_id: str | None = None) -> None:
        if not session_id or Path(session_id).name != session_id:
            raise ValueError("Geçersiz session kimliği.")
        self._ensure_root()
        payload = {
            "session_id": session_id,
            "model": str(model),
            "plan_id": plan_id,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "contents": contents[-self.MAX_MESSAGES :],
        }
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > self.MAX_BYTES:
            raise ValueError("Session bağlamı güvenli boyut sınırını aşıyor.")
        target = self.root / f"{session_id}.json"
        if target.exists() and target.is_symlink():
            raise ValueError("Session dosyası symlink olamaz.")
        temporary: str | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.root, prefix=".session.", delete=False) as stream:
                temporary = stream.name
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
            temporary = None
            if os.name == "posix":
                target.chmod(0o600)
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
        self._trim()

    def load(self, session_id: str) -> dict[str, Any]:
        if not session_id or Path(session_id).name != session_id:
            raise ValueError("Geçersiz session kimliği.")
        path = self.root / f"{session_id}.json"
        if path.is_symlink():
            raise ValueError("Session dosyası symlink olamaz.")
        if not path.is_file():
            raise FileNotFoundError(f"Session bulunamadı: {session_id}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data.get("contents"), list):
            raise ValueError("Session biçimi geçersiz.")
        return data

    def list(self) -> list[dict[str, str]]:
        if not self.root.is_dir():
            return []
        result: list[dict[str, str]] = []
        for path in sorted(self.root.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)[: self.MAX_SESSIONS]:
            if path.is_symlink():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                result.append({
                    "session_id": str(data.get("session_id", path.stem)),
                    "model": str(data.get("model", "")),
                    "updated_at": str(data.get("updated_at", "")),
                })
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                continue
        return result

    def _trim(self) -> None:
        files = sorted(self.root.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
        for path in files[self.MAX_SESSIONS :]:
            if path.is_symlink():
                continue
            try:
                path.unlink()
            except OSError:
                pass
