"""Local, bounded workspace checkpoints for reversible agent edits."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import unified_diff
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class CheckpointInfo:
    id: str
    label: str
    created_at: str
    files: tuple[str, ...]


class CheckpointStore:
    """Snapshot only selected workspace files; never snapshot Darwin metadata."""

    MAX_FILES = 500
    MAX_FILE_BYTES = 1_000_000
    SENSITIVE_NAMES = {
        ".env", ".env.local", ".env.production", ".netrc", "credentials.json",
        "secrets.json", "id_rsa", "id_ed25519",
    }
    SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}

    def __init__(self, workspace: Path, root: Path | None = None) -> None:
        self.workspace = workspace.resolve()
        self.root = (root or self.workspace / ".darwin" / "checkpoints").resolve()

    def _ensure_root(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            self.root.chmod(0o700)

    def create(self, label: str, paths: list[Path] | tuple[Path, ...] = ()) -> CheckpointInfo:
        self._ensure_root()
        selected = self._normalise_paths(paths) if paths else self._workspace_files()
        checkpoint_id = f"cp-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}-{uuid4().hex[:8]}"
        target = self.root / checkpoint_id
        target.mkdir(mode=0o700)
        files: list[str] = []
        try:
            for source in selected:
                relative = source.relative_to(self.workspace)
                destination = target / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                if source.is_file():
                    shutil.copy2(source, destination)
                files.append(relative.as_posix())
            metadata = {
                "id": checkpoint_id,
                "label": str(label).strip()[:200] or "agent değişikliği öncesi",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "files": files,
            }
            (target / "manifest.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
            (target / "manifest.json").chmod(0o600)
            return CheckpointInfo(checkpoint_id, metadata["label"], metadata["created_at"], tuple(files))
        except Exception:
            shutil.rmtree(target, ignore_errors=True)
            raise

    def restore(self, checkpoint_id: str) -> CheckpointInfo:
        info, source_root = self._read(checkpoint_id)
        for relative in info.files:
            source = source_root / relative
            destination = self.workspace / relative
            if source.is_file():
                destination.parent.mkdir(parents=True, exist_ok=True)
                self._atomic_copy(source, destination)
            elif destination.exists():
                destination.unlink()
        return info

    def diff(self, checkpoint_id: str) -> str:
        info, source_root = self._read(checkpoint_id)
        chunks: list[str] = []
        for relative in info.files:
            source_path = source_root / relative
            before = source_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if source_path.exists() else []
            current_path = self.workspace / relative
            after = current_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if current_path.exists() else []
            chunks.extend(unified_diff(before, after, fromfile=f"checkpoint/{relative}", tofile=f"workspace/{relative}"))
        return "".join(chunks) or "Checkpoint ile mevcut çalışma alanı arasında fark yok."

    def info(self, checkpoint_id: str) -> CheckpointInfo:
        return self._read(checkpoint_id)[0]

    def _read(self, checkpoint_id: str) -> tuple[CheckpointInfo, Path]:
        if not checkpoint_id or Path(checkpoint_id).name != checkpoint_id:
            raise ValueError("Geçersiz checkpoint kimliği.")
        root = self.root / checkpoint_id
        manifest = root / "manifest.json"
        if not manifest.is_file():
            raise FileNotFoundError(f"Checkpoint bulunamadı: {checkpoint_id}")
        data = json.loads(manifest.read_text(encoding="utf-8"))
        files = tuple(str(item) for item in data.get("files", []))
        if len(files) > self.MAX_FILES or any(Path(item).is_absolute() or ".." in Path(item).parts for item in files):
            raise ValueError("Checkpoint manifesti güvenli değil.")
        return CheckpointInfo(str(data["id"]), str(data.get("label", "")), str(data.get("created_at", "")), files), root

    def _normalise_paths(self, paths: list[Path] | tuple[Path, ...]) -> list[Path]:
        result: list[Path] = []
        for path in paths:
            candidate = path.resolve()
            try:
                candidate.relative_to(self.workspace)
            except ValueError as exc:
                raise ValueError("Checkpoint yolu çalışma alanı dışına çıkamaz.") from exc
            if self._safe_file(candidate) and (not candidate.exists() or (candidate.is_file() and candidate.stat().st_size <= self.MAX_FILE_BYTES)):
                result.append(candidate)
        return list(dict.fromkeys(result))[: self.MAX_FILES]

    def _workspace_files(self) -> list[Path]:
        result: list[Path] = []
        for path in sorted(self.workspace.rglob("*")):
            if not self._safe_file(path) or not path.is_file() or path.is_symlink() or ".git" in path.parts or ".darwin" in path.parts:
                continue
            if path.stat().st_size <= self.MAX_FILE_BYTES:
                result.append(path)
            if len(result) >= self.MAX_FILES:
                break
        return result

    @classmethod
    def _safe_file(cls, path: Path) -> bool:
        """Never persist common credentials in reversible snapshots."""
        name = path.name.lower()
        return name not in cls.SENSITIVE_NAMES and not name.startswith(".env.") and path.suffix.lower() not in cls.SENSITIVE_SUFFIXES

    @staticmethod
    def _atomic_copy(source: Path, destination: Path) -> None:
        temporary: str | None = None
        with tempfile.NamedTemporaryFile(mode="wb", dir=destination.parent, prefix=f".{destination.name}.", delete=False) as stream:
            temporary = stream.name
            with source.open("rb") as source_stream:
                shutil.copyfileobj(source_stream, stream)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.replace(temporary, destination)
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
