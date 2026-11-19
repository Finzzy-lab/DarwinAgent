"""User-controlled memory and skill suggestion inbox."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


@dataclass
class Suggestion:
    id: str
    kind: str
    title: str
    value: str
    source: str
    status: str = "pending"
    created_at: str = ""

    def __post_init__(self) -> None:
        self.created_at = self.created_at or datetime.now(timezone.utc).isoformat()


class SuggestionStore:
    """Persist candidates separately; nothing is applied without approve()."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.path = self.root / "suggestions.json"
        self.root.mkdir(parents=True, exist_ok=True)
        self._items: dict[str, Suggestion] = {}
        self._load()

    def _load(self) -> None:
        try:
            for item in json.loads(self.path.read_text(encoding="utf-8")).get("suggestions", []):
                value = Suggestion(**item)
                self._items[value.id] = value
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            self._items = {}

    def _save(self) -> None:
        temporary = None
        payload = json.dumps({"version": 1, "suggestions": [asdict(item) for item in self._items.values()]}, ensure_ascii=False, indent=2)
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.root, prefix=".suggestions.", delete=False) as stream:
                temporary = stream.name
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            temporary = None
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def propose(self, kind: str, title: str, value: str, source: str) -> Suggestion:
        item = Suggestion(str(uuid4()), kind, title[:200], value[:2000], source[:200])
        self._items[item.id] = item
        self._save()
        return item
    def pending(self) -> list[Suggestion]:
        return [item for item in self._items.values() if item.status == "pending"]

    def get(self, suggestion_id: str) -> Suggestion:
        return self._items[str(suggestion_id)]

    def approved(self, kind: str | None = None) -> list[Suggestion]:
        return [item for item in self._items.values() if item.status == "approved" and (kind is None or item.kind == kind)]

    def approve(self, suggestion_id: str) -> Suggestion:
        item = self._items[str(suggestion_id)]
        item.status = "approved"
        self._save()
        return item

    def reject(self, suggestion_id: str) -> Suggestion:
        item = self._items[str(suggestion_id)]
        item.status = "rejected"
        self._save()
        return item
