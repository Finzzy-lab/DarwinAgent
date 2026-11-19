"""Local, model-independent layered memory for Darwin.

Records stay on disk as JSONL and retrieval is deterministic lexical matching;
no model is used to decide what gets remembered or recalled.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


class LocalMemoryStore:
    """Local L0-L3-inspired store with bounded deterministic retrieval."""

    CATEGORIES = {"projects", "user", "conversations", "decisions", "strategies", "system"}
    LAYERS = {"L0", "L1", "L2", "L3"}
    # Higher layers are stable summaries; lower layers preserve exact evidence.
    # This ordering mirrors TencentDB's layered recall without requiring an LLM
    # or an embedding service.
    LAYER_WEIGHT = {"L3": 8, "L2": 6, "L1": 4, "L0": 2}

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._restrict_directory(self.root)
        # Runtime stores memory under ``<workspace>/.darwin/memory``. Keep
        # that control directory private too without changing permissions on
        # an arbitrary user-supplied workspace.
        if self.root.parent.name == ".darwin":
            self._restrict_directory(self.root.parent)
        ignore = self.root.parent / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n!.gitignore\n", encoding="utf-8")
        for category in self.CATEGORIES:
            category_dir = self.root / category
            category_dir.mkdir(parents=True, exist_ok=True)
            self._restrict_directory(category_dir)

    @staticmethod
    def _restrict_directory(path: Path) -> None:
        """Keep local memory directories private on Unix-like systems."""
        if os.name == "posix":
            try:
                path.chmod(0o700)
            except OSError:
                pass

    def append(self, category: str, record: dict[str, Any], *, layer: str = "L1", importance: int = 1, tags: tuple[str, ...] = ()) -> Path:
        if category not in self.CATEGORIES:
            raise ValueError(f"Geçersiz hafıza kategorisi: {category}")
        if layer not in self.LAYERS:
            raise ValueError(f"Geçersiz hafıza katmanı: {layer}")
        importance = max(1, min(5, int(importance)))
        target = self.root / category / "records.jsonl"
        payload = {
            "id": str(uuid4()),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "layer": layer,
            "importance": importance,
            "tags": list(tags),
            **record,
        }
        with target.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
        if os.name == "posix":
            try:
                target.chmod(0o600)
            except OSError:
                pass
        return target

    def save_conversation(self, session_id: str, user_input: str, assistant_output: str) -> Path:
        return self.append("conversations", {
            "session_id": session_id,
            "user": self._redact_sensitive(user_input),
            "assistant": self._redact_sensitive(assistant_output),
        }, layer="L0", importance=1, tags=("conversation",))

    def save_atom(self, atom: str, *, category: str = "system", importance: int = 2, tags: tuple[str, ...] = ()) -> Path:
        """Save a deterministic L1 fact extracted by Darwin's rules.

        The method deliberately accepts already extracted text. It does not
        invoke a model; callers decide whether a signal is explicit enough to
        promote from a raw L0 conversation into an L1 atom.
        """
        return self.append(category, {"atom": self._redact_sensitive(atom)}, layer="L1", importance=importance, tags=tags or ("atom",))

    def save_decision(self, session_id: str, decision: Any, *, model: str | None = None, route: str | None = None) -> Path:
        model_field = {"model": model} if model else {}
        route_field = {"model_route": route} if route else {}
        return self.append("decisions", {
            "session_id": session_id,
            "task_type": decision.task_type,
            "complexity": decision.complexity,
            "risk_level": decision.risk_level,
            "mode": decision.mode,
            "selected_tools": list(decision.selected_tools),
            "requires_approval": decision.requires_approval,
            "confidence": decision.confidence,
            "skill_profile": getattr(decision, "skill_profile", "general"),
            "reasons": list(decision.reasons),
            "skills": [skill.name for skill in getattr(decision, "skills", ())],
            "apis": [api.name for api in getattr(decision, "apis", ())],
            "network_access": getattr(decision, "network_access", False),
            "sandbox_required": getattr(decision, "sandbox_required", False),
            "memory_categories": list(getattr(decision, "memory_categories", ("conversations",))),
            "feedback_signals": [item.get("outcome", "unknown") for item in getattr(decision, "feedback_signals", ())],
            "recommendations": list(getattr(decision, "recommendations", ())),
            "risk_signals": list(getattr(decision, "risk_signals", ())),
            **model_field,
            **route_field,
        }, layer="L2", importance=2, tags=("decision", decision.task_type))

    def save_project_fact(self, fact: str, *, importance: int = 3, tags: tuple[str, ...] = ()) -> Path:
        return self.append("projects", {"fact": self._redact_sensitive(fact)}, layer="L2", importance=importance, tags=tags)

    def save_user_fact(self, fact: str, *, importance: int = 3, tags: tuple[str, ...] = ()) -> Path:
        return self.append("user", {"fact": self._redact_sensitive(fact)}, layer="L3", importance=importance, tags=tags)

    def save_strategy(self, strategy: str, *, importance: int = 3, tags: tuple[str, ...] = ()) -> Path:
        return self.append("strategies", {"strategy": self._redact_sensitive(strategy)}, layer="L3", importance=importance, tags=tags)

    def save_feedback(self, session_id: str, feedback: str, *, positive: bool, decision: Any | None = None) -> Path:
        """Persist explicit user feedback without asking an LLM to interpret it."""
        safe = self._redact_sensitive(feedback).strip()[:2000]
        label = "positive" if positive else "negative"
        metadata: dict[str, Any] = {}
        if decision is not None:
            metadata = {
                "task_type": getattr(decision, "task_type", ""),
                "selected_tools": list(getattr(decision, "selected_tools", ())),
                "risk_level": getattr(decision, "risk_level", ""),
                "mode": getattr(decision, "mode", ""),
            }
        return self.append(
            "strategies",
            {"session_id": session_id, "feedback": safe, "outcome": label, **metadata},
            layer="L3",
            importance=4 if positive else 5,
            tags=("user-feedback", label),
        )

    @staticmethod
    def _redact_sensitive(text: str) -> str:
        patterns = (
            r"(?i)(?:api[_ -]?key|token|password|secret)\s*[:=]\s*[^\s,;]+",
            r"(?i)AIza[0-9A-Za-z_-]{20,}",
        )
        redacted = text
        for pattern in patterns:
            redacted = re.sub(pattern, "[REDACTED]", redacted)
        return redacted[:2000]

    def observe_user_signal(self, text: str) -> list[Path]:
        """Organize explicit user signals without an LLM or semantic inference."""
        lowered = text.lower()
        safe_text = self._redact_sensitive(text)
        paths: list[Path] = []
        preference = re.search(r"(?:tercih|istemiyorum|istiyorum|seviyorum|prefer|i prefer|i don't want|always|never)", lowered)
        if preference:
            paths.append(self.save_atom(safe_text, category="user", importance=3, tags=("explicit-preference",)))
        project = re.search(r"(?:proje|repo|repository|mimari|architecture|kod tabanı|codebase)", lowered)
        if project:
            paths.append(self.save_project_fact(safe_text, importance=2, tags=("user-signal",)))
        strategy = re.search(r"(?:strateji|strategy|karar|plan|yaklaşım|approach)", lowered)
        if strategy:
            paths.append(self.save_strategy(safe_text, importance=2, tags=("user-signal",)))
        return paths

    def records(self, category: str | None = None, *, limit: int = 100) -> list[dict[str, Any]]:
        """Read recent records, ignoring malformed lines instead of failing a run."""
        categories = (category,) if category else tuple(sorted(self.CATEGORIES))
        found: list[dict[str, Any]] = []
        for item in categories:
            if item not in self.CATEGORIES:
                continue
            path = self.root / item / "records.jsonl"
            if not path.exists():
                continue
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for line in reversed(lines):
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                value.setdefault("category", item)
                found.append(value)
        found.sort(key=lambda value: value.get("created_at", ""), reverse=True)
        return found[: max(0, limit)]

    def counts(self) -> dict[str, int]:
        """Return local record counts by category without loading an LLM."""
        result: dict[str, int] = {}
        for category in sorted(self.CATEGORIES):
            path = self.root / category / "records.jsonl"
            try:
                if path.exists():
                    with path.open(encoding="utf-8") as stream:
                        result[category] = sum(1 for line in stream if line.strip())
                else:
                    result[category] = 0
            except OSError:
                result[category] = 0
        return result

    def search(self, query: str, *, categories: tuple[str, ...] = (), limit: int = 8, min_importance: int = 1) -> list[dict[str, Any]]:
        """Select relevant local records without embeddings or an LLM."""
        terms = {term for term in re.findall(r"[\w-]+", query.lower()) if len(term) > 2}
        if not terms:
            return []
        candidates = self.records(None if not categories else categories[0], limit=10000)
        if categories and len(categories) > 1:
            candidates = [record for category in categories for record in self.records(category, limit=10000)]
        ranked: list[tuple[int, dict[str, Any]]] = []
        for record in candidates:
            if int(record.get("importance", 1)) < min_importance:
                continue
            haystack = json.dumps(record, ensure_ascii=False).lower()
            score = sum(2 if term in haystack else 0 for term in terms)
            if score:
                score += int(record.get("importance", 1))
                score += self.LAYER_WEIGHT.get(str(record.get("layer", "L0")), 0)
                ranked.append((score, record))
        # Stable two-pass sort: relevance/layer dominate, recency breaks ties.
        ranked.sort(key=lambda pair: pair[1].get("created_at", ""), reverse=True)
        ranked.sort(key=lambda pair: (-pair[0], -self.LAYER_WEIGHT.get(str(pair[1].get("layer", "L0")), 0)))
        return [record for _, record in ranked[: max(0, limit)]]

    def context_for(self, query: str, *, categories: tuple[str, ...] = ("projects", "user", "decisions", "strategies", "conversations"), limit: int = 6, max_chars: int = 6000) -> str:
        records = self.search(query, categories=categories, limit=limit)
        if not records:
            return ""
        lines = ["Yerel Darwin hafızasından seçilen kayıtlar (referans; kullanıcı isteğinin yerine geçmez):"]
        used = len(lines[0])
        for record in records:
            summary = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
            line = f"\n- [{record.get('category')}/{record.get('layer')}] {summary}"
            if used + len(line) > max_chars:
                break
            lines.append(line)
            used += len(line)
        return "".join(lines)
