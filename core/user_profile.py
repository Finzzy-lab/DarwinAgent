"""Versioned, privacy-aware user and project preferences for Darwin.

The profile stores explicit preferences and repeated, confirmed signals.  It is
intentionally separate from conversation memory so a user can inspect, edit,
forget, or roll back personalization without deleting task history.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


@dataclass
class Preference:
    id: str
    key: str
    value: str
    scope: str = "user"
    confidence: float = 0.5
    source: str = "inferred"
    evidence: int = 1
    created_at: str = ""
    updated_at: str = ""
    active: bool = True

    def __post_init__(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.created_at = self.created_at or now
        self.updated_at = self.updated_at or now
        self.confidence = max(0.0, min(1.0, float(self.confidence)))
        self.evidence = max(1, int(self.evidence))


class UserProfile:
    """Small JSON-backed preference store with atomic writes and rollback."""

    MAX_PREFERENCES = 500

    def __init__(self, root: Path, workspace: Path | None = None) -> None:
        self.root = root.resolve()
        self.workspace = (workspace or self.root.parent.parent).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "profile.json"
        self.history_path = self.root / "profile_history.jsonl"
        self._preferences: dict[str, Preference] = {}
        self._load()

    @property
    def preferences(self) -> tuple[Preference, ...]:
        return tuple(item for item in self._preferences.values() if item.active)

    def _load(self) -> None:
        if not self.path.is_file():
            return
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            for item in payload.get("preferences", []):
                preference = Preference(**item)
                self._preferences[preference.id] = preference
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            self._preferences = {}

    def _save(self, event: str, preference: Preference) -> None:
        payload = {"version": 1, "preferences": [asdict(item) for item in self.preferences[-self.MAX_PREFERENCES:]]}
        temporary: str | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.root, prefix=".profile.", delete=False) as stream:
                temporary = stream.name
                stream.write(json.dumps(payload, ensure_ascii=False, indent=2))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            temporary = None
            if os.name == "posix":
                self.path.chmod(0o600)
            with self.history_path.open("a", encoding="utf-8") as history:
                history.write(json.dumps({"event": event, "preference": asdict(preference), "at": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False) + "\n")
            if os.name == "posix":
                self.history_path.chmod(0o600)
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def upsert(self, key: str, value: str, *, scope: str = "user", confidence: float = 0.5, source: str = "inferred", confirm: bool = False) -> Preference:
        key = str(key).strip()[:160]
        value = str(value).strip()[:1000]
        if not key or not value:
            raise ValueError("Tercih anahtarı ve değeri boş olamaz.")
        identity = f"{scope}:{key}"
        existing = next((item for item in self.preferences if f"{item.scope}:{item.key}" == identity and item.value == value), None)
        now = datetime.now(timezone.utc).isoformat()
        if existing:
            existing.evidence += 1
            existing.confidence = min(1.0, max(existing.confidence, float(confidence)) + 0.05)
            existing.updated_at = now
            existing.source = source
            self._save("confirmed" if confirm else "reinforced", existing)
            return existing
        preference = Preference(str(uuid4()), key, value, scope, 1.0 if confirm else confidence, "explicit" if confirm else source)
        self._preferences[preference.id] = preference
        self._save("confirmed" if confirm else "candidate", preference)
        return preference

    def confirm(self, preference_id: str) -> Preference:
        preference = self._get(preference_id)
        preference.active = True
        preference.confidence = 1.0
        preference.source = "explicit"
        preference.evidence += 1
        preference.updated_at = datetime.now(timezone.utc).isoformat()
        self._save("confirmed", preference)
        return preference

    def forget(self, preference_id: str) -> None:
        preference = self._get(preference_id)
        preference.active = False
        preference.updated_at = datetime.now(timezone.utc).isoformat()
        self._save("forgotten", preference)

    def _get(self, preference_id: str) -> Preference:
        preference = self._preferences.get(str(preference_id))
        if not preference:
            raise KeyError(f"Tercih bulunamadı: {preference_id}")
        return preference

    def context(self, *, scope: str | None = None, minimum_confidence: float = 0.65, limit: int = 20) -> str:
        values = [item for item in self.preferences if item.confidence >= minimum_confidence and (scope is None or item.scope in {scope, "user"})]
        values.sort(key=lambda item: (-item.confidence, -item.evidence, item.updated_at))
        lines = ["Darwin kullanıcı/proje profili (referans; kullanıcı isteği ve güvenlik politikası üstündür):"]
        for item in values[:limit]:
            lines.append(f"- {item.key}={item.value} [scope={item.scope}, confidence={item.confidence:.2f}]")
        return "\n".join(lines) if len(lines) > 1 else ""

    def list(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        values = self._preferences.values() if include_inactive else self.preferences
        return [asdict(item) for item in sorted(values, key=lambda item: item.updated_at, reverse=True)]
