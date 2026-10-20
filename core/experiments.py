"""Reversible strategy experiments for Darwin's controlled self-improvement."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


VALID_STATUSES = {"candidate", "shadow", "promoted", "rolled_back"}


@dataclass
class StrategyExperiment:
    id: str
    name: str
    strategy: str
    status: str = "candidate"
    evidence: int = 0
    score: float = 0.0
    created_at: str = ""
    updated_at: str = ""

    def __post_init__(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.created_at = self.created_at or now
        self.updated_at = self.updated_at or now
        if self.status not in VALID_STATUSES:
            raise ValueError(f"Geçersiz deney durumu: {self.status}")


class ExperimentStore:
    """Persist strategy candidates; promotion is explicit and reversible."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "experiments.json"
        self._items: dict[str, StrategyExperiment] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            for item in json.loads(self.path.read_text(encoding="utf-8")).get("experiments", []):
                experiment = StrategyExperiment(**item)
                self._items[experiment.id] = experiment
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            self._items = {}

    def _save(self) -> None:
        temporary: str | None = None
        payload = {"version": 1, "experiments": [asdict(item) for item in self._items.values()]}
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.root, prefix=".experiments.", delete=False) as stream:
                temporary = stream.name
                stream.write(json.dumps(payload, ensure_ascii=False, indent=2))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            temporary = None
            if os.name == "posix":
                self.path.chmod(0o600)
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass

    def propose(self, name: str, strategy: str) -> StrategyExperiment:
        item = StrategyExperiment(str(uuid4()), str(name).strip()[:160], str(strategy).strip()[:2000])
        if not item.name or not item.strategy:
            raise ValueError("Deney adı ve stratejisi boş olamaz.")
        self._items[item.id] = item
        self._save()
        return item

    def observe(self, experiment_id: str, score: float) -> StrategyExperiment:
        item = self._get(experiment_id)
        item.evidence += 1
        item.score = max(0.0, min(1.0, float(score)))
        item.status = "shadow"
        item.updated_at = datetime.now(timezone.utc).isoformat()
        self._save()
        return item

    def promote(self, experiment_id: str, *, minimum_evidence: int = 3, minimum_score: float = 0.75) -> StrategyExperiment:
        item = self._get(experiment_id)
        if item.evidence < minimum_evidence or item.score < minimum_score:
            raise ValueError("Deney yeterli kanıt ve başarı skoruna ulaşmadı.")
        item.status = "promoted"
        item.updated_at = datetime.now(timezone.utc).isoformat()
        self._save()
        return item

    def rollback(self, experiment_id: str) -> StrategyExperiment:
        item = self._get(experiment_id)
        item.status = "rolled_back"
        item.updated_at = datetime.now(timezone.utc).isoformat()
        self._save()
        return item

    def list(self) -> list[dict]:
        return [asdict(item) for item in sorted(self._items.values(), key=lambda item: item.updated_at, reverse=True)]

    def context(self, limit: int = 10) -> str:
        active = [item for item in self._items.values() if item.status == "promoted"]
        active.sort(key=lambda item: (-item.score, -item.evidence, item.updated_at))
        if not active:
            return ""
        lines = ["Darwin tarafından doğrulanmış stratejiler (referans):"]
        lines.extend(f"- {item.name}: {item.strategy} [score={item.score:.2f}, evidence={item.evidence}]" for item in active[:limit])
        return "\n".join(lines)

    def _get(self, experiment_id: str) -> StrategyExperiment:
        item = self._items.get(str(experiment_id))
        if not item:
            raise KeyError(f"Deney bulunamadı: {experiment_id}")
        return item
