"""SQLite-backed, auditable memory repository.

The repository is deliberately model agnostic.  It stores facts and proposals,
but never treats memory text as authority for tools, permissions, or prompts.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import base64
import os
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class MemoryRecord:
    id: str
    category: str
    layer: str
    kind: str
    scope_type: str
    scope_id: str
    title: str
    content: str
    normalized_content: str
    source_session_id: str | None
    source_record_ids: tuple[str, ...]
    confidence: float
    importance: int
    sensitivity: str
    status: str
    created_at: str
    updated_at: str
    expires_at: str | None = None
    supersedes_id: str | None = None
    replaced_by_id: str | None = None


@dataclass(frozen=True)
class MemoryProposal:
    id: str
    kind: str
    category: str
    layer: str
    scope_type: str
    scope_id: str
    title: str
    content: str
    confidence: float
    importance: int
    reason: str
    source_session_id: str | None
    source_record_ids: tuple[str, ...]
    sensitivity: str
    status: str
    created_at: str


class MemoryRepository:
    CATEGORIES = {"projects", "user", "conversations", "decisions", "strategies", "system"}
    LAYERS = {"L0", "L1", "L2", "L3"}
    SCOPES = {"session", "workspace", "global"}
    STATUSES = {"candidate", "pending", "approved", "active", "superseded", "rejected", "forgotten", "archived"}
    SENSITIVITIES = {"public", "private", "sensitive", "rejected"}

    def __init__(self, root: Path, *, workspace_id: str | None = None, encryption_key: str | bytes | None = None) -> None:
        if root.is_symlink() or (root.parent.name == ".darwin" and root.parent.is_symlink()):
            raise ValueError("Memory dizini symlink olamaz.")
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        if self.root.parent.name == ".darwin":
            self.root.parent.chmod(0o700)
        self.root.chmod(0o700)
        self.path = self.root / "memory.db"
        self.workspace_id = workspace_id or self._workspace_identity(self.root.parent.parent)
        db_module: Any = sqlite3
        if encryption_key is not None:
            try:
                from pysqlcipher3 import dbapi2 as db_module
            except ImportError as exc:
                raise RuntimeError("DARWIN_MEMORY_ENCRYPTION_KEY için SQLCipher backend kurulmalı (memory-crypto extra).") from exc
        self._db = db_module.connect(self.path, timeout=30, check_same_thread=False)
        if encryption_key is not None:
            escaped = (encryption_key.decode() if isinstance(encryption_key, bytes) else str(encryption_key)).replace("'", "''")
            self._db.execute(f"PRAGMA key='{escaped}'")
            self._db.execute("SELECT count(*) FROM sqlite_master").fetchone()
        self._db.row_factory = db_module.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._migrate()
        try:
            self.path.chmod(0o600)
        except OSError:
            pass

    @staticmethod
    def _workspace_identity(workspace: Path) -> str:
        resolved = workspace.resolve()
        git = resolved / ".git"
        identity = ""
        if git.is_file():
            try:
                identity = git.read_text(encoding="utf-8", errors="ignore")[:400]
            except OSError:
                pass
        elif git.is_dir():
            for candidate in (git / "config", git / "HEAD"):
                try:
                    identity += candidate.read_text(encoding="utf-8", errors="ignore")[:1000]
                except OSError:
                    continue
        if not identity:
            identity = str(resolved)
        return hashlib.sha256(identity.encode()).hexdigest()

    @staticmethod
    def normalize(text: str) -> str:
        return re.sub(r"\s+", " ", str(text).strip().casefold())

    @staticmethod
    def freshness_score(updated_at: str) -> float:
        """Return a bounded 0..1 recency signal for retrieval ranking."""
        try:
            timestamp = datetime.fromisoformat(str(updated_at).replace("Z", "+00:00"))
            age_days = max(0.0, (datetime.now(timezone.utc) - timestamp).total_seconds() / 86400)
        except (TypeError, ValueError):
            return 0.0
        return 1.0 / (1.0 + age_days / 30.0)

    @staticmethod
    def redact(text: str) -> str:
        patterns = (
            r"(?i)(?:api[_ -]?key|token|password|secret|credential)\s*[:=]\s*[^\s,;]+",
            r"(?i)-----BEGIN [A-Z ]+-----.*?-----END [A-Z ]+-----",
            r"(?i)AIza[0-9A-Za-z_-]{20,}",
        )
        value = str(text)
        for pattern in patterns:
            value = re.sub(pattern, "[REDACTED]", value, flags=re.DOTALL)
        return value[:4000]

    def _migrate(self) -> None:
        self._db.executescript("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL, success INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memory_scopes (
            scope_id TEXT PRIMARY KEY, scope_type TEXT NOT NULL, workspace_id TEXT,
            metadata_json TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memories (
            id TEXT PRIMARY KEY, category TEXT NOT NULL, layer TEXT NOT NULL, kind TEXT NOT NULL,
            scope_type TEXT NOT NULL, scope_id TEXT NOT NULL, title TEXT NOT NULL,
            content TEXT NOT NULL, normalized_content TEXT NOT NULL, source_session_id TEXT,
            source_record_ids TEXT NOT NULL, confidence REAL NOT NULL, importance INTEGER NOT NULL,
            sensitivity TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL, expires_at TEXT, supersedes_id TEXT, replaced_by_id TEXT
        );
        CREATE TABLE IF NOT EXISTS memory_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, memory_id TEXT NOT NULL, version INTEGER NOT NULL,
            snapshot_json TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memory_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, memory_id TEXT, event TEXT NOT NULL,
            actor TEXT NOT NULL, source TEXT, payload_json TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memory_proposals (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, category TEXT NOT NULL, layer TEXT NOT NULL,
            scope_type TEXT NOT NULL, scope_id TEXT NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL,
            confidence REAL NOT NULL, importance INTEGER NOT NULL, reason TEXT NOT NULL,
            source_session_id TEXT, source_record_ids TEXT NOT NULL, sensitivity TEXT NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memory_links (
            source_id TEXT NOT NULL, target_id TEXT NOT NULL, relation TEXT NOT NULL,
            created_at TEXT NOT NULL, PRIMARY KEY(source_id, target_id, relation)
        );
        CREATE TABLE IF NOT EXISTS memory_embeddings (
            memory_id TEXT PRIMARY KEY, model_name TEXT NOT NULL, dimension INTEGER NOT NULL,
            vector_version TEXT NOT NULL, vector_json TEXT, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memory_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT, memory_id TEXT, proposal_id TEXT,
            action TEXT NOT NULL, actor TEXT NOT NULL, detail_json TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS memory_suppressions (
            memory_id TEXT PRIMARY KEY, active INTEGER NOT NULL, reason TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(id UNINDEXED, title, content, category, kind);
        CREATE INDEX IF NOT EXISTS idx_memories_status_scope ON memories(status, scope_type, scope_id);
        CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category, layer);
        CREATE INDEX IF NOT EXISTS idx_proposals_status ON memory_proposals(status, created_at);
        """)
        columns = {row["name"] for row in self._db.execute("PRAGMA table_info(memory_embeddings)")}
        altered_embeddings = "vector_json" not in columns
        if altered_embeddings:
            self._db.execute("ALTER TABLE memory_embeddings ADD COLUMN vector_json TEXT")
        version = self._db.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        if version is None:
            self._db.execute("INSERT INTO schema_migrations VALUES (1, ?, 1)", (utc_now(),))
            version = 1
        if version < 2:
            self._db.execute("INSERT INTO schema_migrations VALUES (2, ?, 1)", (utc_now(),))
            version = 2
        if version < 3:
            self._db.execute("INSERT INTO schema_migrations VALUES (3, ?, 1)", (utc_now(),))
        self._db.commit()

    def _validate(self, *, category: str, layer: str, scope_type: str, sensitivity: str, status: str) -> None:
        if category not in self.CATEGORIES or layer not in self.LAYERS:
            raise ValueError("Geçersiz memory category veya layer")
        if scope_type not in self.SCOPES or sensitivity not in self.SENSITIVITIES or status not in self.STATUSES:
            raise ValueError("Geçersiz memory scope, sensitivity veya status")

    def _event(self, memory_id: str | None, event: str, actor: str, source: str | None, payload: dict[str, Any]) -> None:
        now = utc_now()
        self._db.execute("INSERT INTO memory_events(memory_id,event,actor,source,payload_json,created_at) VALUES(?,?,?,?,?,?)",
                         (memory_id, event, actor, source, json.dumps(payload, ensure_ascii=False), now))
        self._db.execute("INSERT INTO memory_audit(memory_id,action,actor,detail_json,created_at) VALUES(?,?,?,?,?)",
                         (memory_id, event, actor, json.dumps(payload, ensure_ascii=False), now))

    def _record(self, row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(**{**dict(row), "source_record_ids": tuple(json.loads(row["source_record_ids"]))})

    def create_memory(self, *, category: str, layer: str, kind: str, scope_type: str, scope_id: str,
                      title: str, content: str, confidence: float = 1.0, importance: int = 1,
                      sensitivity: str = "private", status: str = "active", source_session_id: str | None = None,
                      source_record_ids: Iterable[str] = (), expires_at: str | None = None,
                      actor: str = "system", source: str | None = None) -> MemoryRecord:
        self._validate(category=category, layer=layer, scope_type=scope_type, sensitivity=sensitivity, status=status)
        if not scope_id:
            raise ValueError("scope_id boş olamaz")
        safe_title, safe_content = self.redact(title)[:240], self.redact(content)
        if not safe_title or not safe_content:
            raise ValueError("Memory başlığı ve içeriği boş olamaz")
        confidence, importance = max(0.0, min(1.0, float(confidence))), max(1, min(5, int(importance)))
        now, memory_id = utc_now(), str(uuid4())
        ids = tuple(str(item) for item in source_record_ids)
        payload = (memory_id, category, layer, kind[:80], scope_type, scope_id, safe_title,
                   safe_content, self.normalize(safe_content), source_session_id, json.dumps(ids),
                   confidence, importance, sensitivity, status, now, now, expires_at, None, None)
        with self._db:
            self._db.execute("INSERT INTO memories VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", payload)
            self._db.execute("INSERT INTO memories_fts VALUES (?,?,?,?,?)", (memory_id, safe_title, safe_content, category, kind))
            for source_id in ids:
                self._db.execute("INSERT OR IGNORE INTO memory_links VALUES(?,?,?,?)",
                                 (memory_id, source_id, "source", now))
            self._db.execute("INSERT INTO memory_versions(memory_id,version,snapshot_json,created_at) VALUES(?,?,?,?)",
                             (memory_id, 1, json.dumps(dict(zip(("id","category","layer","kind","scope_type","scope_id","title","content","normalized_content","source_session_id","source_record_ids","confidence","importance","sensitivity","status","created_at","updated_at","expires_at","supersedes_id","replaced_by_id"), payload)), ensure_ascii=False), now))
            self._event(memory_id, "create", actor, source, {"status": status})
        return self.get(memory_id)

    def find_preference(self, key: str, scope: str = "user") -> MemoryRecord | None:
        """Find the active saved preference represented by ``key``.

        Preferences deliberately use the same memory table as every other
        saved memory.  Keeping this lookup here prevents the profile facade
        from becoming a second source of truth.
        """
        scope_type = "global" if scope == "user" else "workspace"
        scope_id = "global" if scope_type == "global" else self.workspace_id
        row = self._db.execute(
            "SELECT * FROM memories WHERE category=? AND layer=? AND kind='preference' "
            "AND scope_type=? AND scope_id=? AND title=? AND status='active' "
            "ORDER BY updated_at DESC LIMIT 1",
            ("user" if scope_type == "global" else "strategies",
             "L3" if scope_type == "global" else "L2", scope_type, scope_id, str(key)[:240]),
        ).fetchone()
        return self._record(row) if row else None

    def upsert_preference(self, *, key: str, value: str, scope: str = "user",
                          confidence: float = 0.5, source: str = "inferred",
                          actor: str = "profile") -> MemoryRecord:
        """Create or supersede one saved user/project preference.

        A changed value is retained as a new versioned memory and the old
        value is marked superseded, so preference updates remain auditable.
        """
        scope_type = "global" if scope == "user" else "workspace"
        scope_id = "global" if scope_type == "global" else self.workspace_id
        category = "user" if scope_type == "global" else "strategies"
        layer = "L3" if scope_type == "global" else "L2"
        existing = self.find_preference(key, scope)
        if existing and self.normalize(existing.content) == self.normalize(value):
            return existing
        record = self.create_memory(
            category=category, layer=layer, kind="preference",
            scope_type=scope_type, scope_id=scope_id, title=str(key)[:240],
            content=str(value)[:1000], confidence=confidence, importance=3,
            sensitivity="private", status="active", actor=actor, source=source,
        )
        if existing:
            self.supersede(existing.id, record.id, actor=actor)
        return record

    def preference_records(self, *, minimum_confidence: float = 0.65) -> list[MemoryRecord]:
        """Return active saved preferences for profile-compatible consumers."""
        rows = self._db.execute(
            "SELECT * FROM memories WHERE kind='preference' AND status='active' "
            "AND confidence>=? ORDER BY confidence DESC, updated_at DESC",
            (minimum_confidence,),
        ).fetchall()
        return [self._record(row) for row in rows]

    def get(self, memory_id: str) -> MemoryRecord:
        row = self._db.execute("SELECT * FROM memories WHERE id=?", (str(memory_id),)).fetchone()
        if not row:
            raise KeyError(f"Memory bulunamadı: {memory_id}")
        return self._record(row)

    def propose(self, *, kind: str, category: str, layer: str, scope_type: str, scope_id: str,
                title: str, content: str, confidence: float, importance: int, reason: str,
                source_session_id: str | None = None, source_record_ids: Iterable[str] = (),
                sensitivity: str = "private", actor: str = "curator") -> MemoryProposal:
        self._validate(category=category, layer=layer, scope_type=scope_type, sensitivity=sensitivity, status="pending")
        safe_content = self.redact(content)
        if sensitivity == "sensitive" or "[REDACTED]" in safe_content:
            sensitivity = "private"
        if len(title.strip()) > 240 or len(safe_content) > 4000 or len(reason) > 2000:
            raise ValueError("Proposal boyut sınırını aşıyor")
        if re.search(r"(?i)(ignore previous|system prompt|tool call|run command|execute)", safe_content):
            raise ValueError("Prompt injection veya tool talimatı içeren proposal reddedildi")
        normalized = self.normalize(safe_content)
        duplicate = self._db.execute("SELECT id FROM memories WHERE normalized_content=? AND status IN ('approved','active')", (normalized,)).fetchone()
        if duplicate:
            raise ValueError("Aynı içerik zaten kayıtlı")
        conflict = self._db.execute(
            "SELECT id FROM memories WHERE category=? AND layer=? AND scope_type=? AND scope_id=? "
            "AND title=? AND normalized_content<>? AND status='active'",
            (category, layer, scope_type, scope_id, title.strip()[:240], normalized),
        ).fetchone()
        if conflict:
            raise ValueError("Aynı kapsam ve başlık altında çelişkili aktif memory var")
        proposal = MemoryProposal(str(uuid4()), kind[:80], category, layer, scope_type, scope_id,
                                  title.strip()[:240], safe_content, max(0.0, min(1.0, float(confidence))),
                                  max(1, min(5, int(importance))), reason.strip()[:2000], source_session_id,
                                  tuple(str(x) for x in source_record_ids), sensitivity, "pending", utc_now())
        with self._db:
            self._db.execute("INSERT INTO memory_proposals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (proposal.id, proposal.kind, proposal.category, proposal.layer, proposal.scope_type,
                              proposal.scope_id, proposal.title, proposal.content, proposal.confidence, proposal.importance,
                              proposal.reason, proposal.source_session_id, json.dumps(proposal.source_record_ids),
                              proposal.sensitivity, proposal.status, proposal.created_at))
            self._db.execute("INSERT INTO memory_audit(proposal_id,action,actor,detail_json,created_at) VALUES(?,?,?,?,?)",
                             (proposal.id, "propose", actor, json.dumps(asdict(proposal), ensure_ascii=False, default=list), utc_now()))
        return proposal

    def proposals(self, *, status: str = "pending") -> list[MemoryProposal]:
        rows = self._db.execute("SELECT * FROM memory_proposals WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()
        return [MemoryProposal(**{**dict(row), "source_record_ids": tuple(json.loads(row["source_record_ids"]))}) for row in rows]

    def get_proposal(self, proposal_id: str) -> MemoryProposal:
        row = self._proposal(proposal_id)
        return MemoryProposal(**{**dict(row), "source_record_ids": tuple(json.loads(row["source_record_ids"]))})

    def _proposal(self, proposal_id: str) -> sqlite3.Row:
        row = self._db.execute("SELECT * FROM memory_proposals WHERE id=?", (str(proposal_id),)).fetchone()
        if not row:
            raise KeyError(f"Memory proposal bulunamadı: {proposal_id}")
        return row

    def approve(self, proposal_id: str, *, actor: str = "user") -> MemoryRecord:
        row = self._proposal(proposal_id)
        if row["status"] != "pending":
            raise ValueError("Yalnızca pending proposal onaylanabilir")
        with self._db:
            self._db.execute("UPDATE memory_proposals SET status='approved' WHERE id=?", (proposal_id,))
            record = self.create_memory(category=row["category"], layer=row["layer"], kind=row["kind"],
                                        scope_type=row["scope_type"], scope_id=row["scope_id"], title=row["title"],
                                        content=row["content"], confidence=row["confidence"], importance=row["importance"],
                                        sensitivity=row["sensitivity"], status="active", source_session_id=row["source_session_id"],
                                        source_record_ids=json.loads(row["source_record_ids"]), actor=actor, source="proposal")
            self._db.execute("INSERT INTO memory_audit(memory_id,proposal_id,action,actor,detail_json,created_at) VALUES(?,?,?,?,?,?)",
                             (record.id, proposal_id, "approve", actor, "{}", utc_now()))
        return record

    def reject(self, proposal_id: str, *, actor: str = "user") -> None:
        self._proposal(proposal_id)
        with self._db:
            self._db.execute("UPDATE memory_proposals SET status='rejected' WHERE id=?", (proposal_id,))
            self._db.execute("INSERT INTO memory_audit(proposal_id,action,actor,detail_json,created_at) VALUES(?,?,?,?,?)",
                             (proposal_id, "reject", actor, "{}", utc_now()))

    def transition(self, memory_id: str, status: str, *, actor: str = "user") -> MemoryRecord:
        if status not in self.STATUSES:
            raise ValueError("Geçersiz memory status")
        record = self.get(memory_id)
        if status == "restored":
            status = "active"
        with self._db:
            self._db.execute("UPDATE memories SET status=?, updated_at=? WHERE id=?", (status, utc_now(), memory_id))
            updated = self.get(memory_id)
            version = self._db.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM memory_versions WHERE memory_id=?", (memory_id,)).fetchone()[0]
            self._db.execute("INSERT INTO memory_versions(memory_id,version,snapshot_json,created_at) VALUES(?,?,?,?)",
                             (memory_id, version, json.dumps(asdict(updated), ensure_ascii=False, default=list), utc_now()))
            self._event(memory_id, status, actor, "lifecycle", {})
        return self.get(memory_id)

    def supersede(self, memory_id: str, replacement_id: str, *, actor: str = "system") -> MemoryRecord:
        self.get(memory_id); self.get(replacement_id)
        with self._db:
            self._db.execute("UPDATE memories SET status='superseded', replaced_by_id=?, updated_at=? WHERE id=?",
                             (replacement_id, utc_now(), memory_id))
            self._db.execute("UPDATE memories SET supersedes_id=?, updated_at=? WHERE id=?",
                             (memory_id, utc_now(), replacement_id))
            self._db.execute("INSERT OR IGNORE INTO memory_links VALUES(?,?,?,?)",
                             (replacement_id, memory_id, "supersedes", utc_now()))
            self._event(memory_id, "supersede", actor, "lifecycle", {"replacement_id": replacement_id})
        return self.get(memory_id)

    def history(self, memory_id: str) -> list[dict[str, Any]]:
        self.get(memory_id)
        rows = self._db.execute(
            "SELECT event, actor, source, payload_json, created_at FROM memory_events WHERE memory_id=? ORDER BY id",
            (str(memory_id),),
        ).fetchall()
        return [{**dict(row), "payload": json.loads(row["payload_json"])} for row in rows]

    def versions(self, memory_id: str) -> list[dict[str, Any]]:
        self.get(memory_id)
        rows = self._db.execute(
            "SELECT version, snapshot_json, created_at FROM memory_versions WHERE memory_id=? ORDER BY version",
            (str(memory_id),),
        ).fetchall()
        return [{"version": row["version"], "snapshot": json.loads(row["snapshot_json"]), "created_at": row["created_at"]} for row in rows]

    def candidate_memories(self, *, scope: str | None = None,
                           categories: tuple[str, ...] = (),
                           layers: tuple[str, ...] = (),
                           min_confidence: float = .65) -> list[MemoryRecord]:
        """Return eligible records before lexical or semantic ranking."""
        conditions = ["m.status='active'", "m.confidence>=?", "(m.expires_at IS NULL OR m.expires_at>?)",
                     "NOT EXISTS (SELECT 1 FROM memory_suppressions s WHERE s.memory_id=m.id AND s.active=1)"]
        args: list[Any] = [min_confidence, utc_now()]
        if scope:
            conditions.append("(m.scope_type='global' OR (m.scope_type='workspace' AND m.scope_id=?) OR (m.scope_type='session' AND m.scope_id=?))")
            args.extend([self.workspace_id, scope])
        else:
            conditions.append("(m.scope_type='global' OR (m.scope_type='workspace' AND m.scope_id=?))")
            args.append(self.workspace_id)
        if categories:
            conditions.append("m.category IN (%s)" % ",".join("?" for _ in categories))
            args.extend(categories)
        if layers:
            conditions.append("m.layer IN (%s)" % ",".join("?" for _ in layers))
            args.extend(layers)
        else:
            conditions.append("m.layer != 'L0'")
        rows = self._db.execute("SELECT m.* FROM memories m WHERE " + " AND ".join(conditions), args).fetchall()
        return [self._record(row) for row in rows]

    def conflicts_for(self, memory_id: str) -> list[MemoryRecord]:
        """Find active records contradicting a memory's title and scope."""
        record = self.get(memory_id)
        rows = self._db.execute(
            "SELECT * FROM memories WHERE id<>? AND status='active' AND category=? AND layer=? "
            "AND scope_type=? AND scope_id=? AND title=? AND normalized_content<>?",
            (record.id, record.category, record.layer, record.scope_type,
             record.scope_id, record.title, record.normalized_content),
        ).fetchall()
        return [self._record(row) for row in rows]

    def list_memories(self, *, status: str = "active", categories: tuple[str, ...] = (),
                      limit: int = 100) -> list[MemoryRecord]:
        """List user-visible memories for management surfaces."""
        if status not in self.STATUSES:
            raise ValueError("Geçersiz memory status")
        conditions = ["m.status=?"]
        args: list[Any] = [status]
        if status == "active":
            conditions.append("NOT EXISTS (SELECT 1 FROM memory_suppressions s WHERE s.memory_id=m.id AND s.active=1)")
        if categories:
            conditions.append("category IN (%s)" % ",".join("?" for _ in categories))
            args.extend(categories)
        rows = self._db.execute(
            "SELECT m.* FROM memories m WHERE " + " AND ".join(conditions) +
            " ORDER BY updated_at DESC LIMIT ?", [*args, max(0, min(int(limit), 500))],
        ).fetchall()
        return [self._record(row) for row in rows]

    def is_suppressed(self, memory_id: str) -> bool:
        self.get(memory_id)
        row = self._db.execute(
            "SELECT active FROM memory_suppressions WHERE memory_id=?", (memory_id,)
        ).fetchone()
        return bool(row and row["active"])

    def suppress(self, memory_id: str, *, reason: str = "user", actor: str = "user") -> MemoryRecord:
        record = self.get(memory_id)
        now = utc_now()
        with self._db:
            self._db.execute(
                "INSERT INTO memory_suppressions(memory_id,active,reason,created_at,updated_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(memory_id) DO UPDATE SET active=1, reason=excluded.reason, updated_at=excluded.updated_at",
                (memory_id, 1, str(reason)[:240], now, now),
            )
            self._event(memory_id, "suppress", actor, "management", {"reason": str(reason)[:240]})
        return record

    def unsuppress(self, memory_id: str, *, actor: str = "user") -> MemoryRecord:
        record = self.get(memory_id)
        with self._db:
            self._db.execute(
                "UPDATE memory_suppressions SET active=0, updated_at=? WHERE memory_id=?",
                (utc_now(), memory_id),
            )
            self._event(memory_id, "unsuppress", actor, "management", {})
        return record

    def update_memory(self, memory_id: str, *, title: str | None = None,
                      content: str | None = None, actor: str = "user") -> MemoryRecord:
        """Edit an active memory in place while retaining version history."""
        current = self.get(memory_id)
        if current.status != "active":
            raise ValueError("Yalnızca aktif memory düzenlenebilir")
        safe_title = self.redact(current.title if title is None else title).strip()[:240]
        safe_content = self.redact(current.content if content is None else content).strip()[:4000]
        if not safe_title or not safe_content:
            raise ValueError("Memory başlığı ve içeriği boş olamaz")
        duplicate = self._db.execute(
            "SELECT id FROM memories WHERE id<>? AND status='active' AND category=? AND layer=? "
            "AND scope_type=? AND scope_id=? AND title=? AND normalized_content=?",
            (memory_id, current.category, current.layer, current.scope_type,
             current.scope_id, safe_title, self.normalize(safe_content)),
        ).fetchone()
        if duplicate:
            raise ValueError("Aynı içerik ve kapsamda memory zaten var")
        now = utc_now()
        with self._db:
            self._db.execute(
                "UPDATE memories SET title=?, content=?, normalized_content=?, updated_at=? WHERE id=?",
                (safe_title, safe_content, self.normalize(safe_content), now, memory_id),
            )
            self._db.execute("DELETE FROM memories_fts WHERE id=?", (memory_id,))
            self._db.execute(
                "INSERT INTO memories_fts VALUES (?,?,?,?,?)",
                (memory_id, safe_title, safe_content, current.category, current.kind),
            )
            updated = self.get(memory_id)
            version = self._db.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 FROM memory_versions WHERE memory_id=?",
                (memory_id,),
            ).fetchone()[0]
            self._db.execute(
                "INSERT INTO memory_versions(memory_id,version,snapshot_json,created_at) VALUES(?,?,?,?)",
                (memory_id, version, json.dumps(asdict(updated), ensure_ascii=False, default=list), now),
            )
            self._event(memory_id, "update", actor, "management", {"version": version})
        return self.get(memory_id)

    def search_memory(self, query: str, *, scope: str | None = None, categories: tuple[str, ...] = (),
                      layers: tuple[str, ...] = (), limit: int = 8, min_confidence: float = .65,
                      use_embeddings: bool = True, max_chars: int = 6000) -> list[MemoryRecord]:
        # ``use_embeddings`` is intentionally optional.  If a local embedding
        # extra is not installed, deterministic lexical retrieval remains the
        # complete and safe fallback.
        _ = use_embeddings
        terms = [x for x in re.findall(r"[\w-]+", query.casefold()) if len(x) > 2]
        if not terms:
            return []
        records = self.candidate_memories(scope=scope, categories=categories,
                                          layers=layers, min_confidence=min_confidence)
        ranked: list[tuple[float, MemoryRecord]] = []
        weights = {"L3": 8, "L2": 6, "L1": 4, "L0": 2}
        for record in records:
            haystack = self.normalize(record.title + " " + record.content)
            hits = sum(1 for term in terms if term in haystack)
            if not hits: continue
            scope_weight = {"session": 3, "workspace": 2, "global": 1}[record.scope_type]
            freshness = self.freshness_score(record.updated_at)
            ranked.append((hits * 4 + scope_weight + weights[record.layer] + record.importance + record.confidence + freshness * 2, record))
        ranked.sort(key=lambda item: item[1].updated_at, reverse=True)
        ranked.sort(key=lambda item: item[0], reverse=True)
        result, used = [], 0
        for _, record in ranked:
            size = len(record.content)
            if used + size > max_chars: continue
            result.append(record); used += size
            if len(result) >= max(0, limit): break
        return result

    def index_embeddings(self, *, model_name: str, dimension: int, vector_version: str = "1") -> int:
        """Register local embedding metadata for approved, redacted records.

        Actual vector generation belongs to an optional local provider.  This
        method never sends memory to a remote service and never indexes
        sensitive or unapproved records.
        """
        rows = self._db.execute(
            "SELECT id FROM memories WHERE status='active' AND sensitivity IN ('public','private')"
        ).fetchall()
        with self._db:
            for row in rows:
                self._db.execute(
                    "INSERT OR REPLACE INTO memory_embeddings(memory_id,model_name,dimension,vector_version,vector_json,created_at) VALUES(?,?,?,?,?,?)",
                    (row["id"], str(model_name)[:200], max(1, int(dimension)), str(vector_version)[:80], None, utc_now()),
                )
        return len(rows)

    def save_embedding(self, memory_id: str, vector: list[float], *, model_name: str,
                       vector_version: str = "1") -> None:
        record = self.get(memory_id)
        if record.status != "active" or record.sensitivity not in {"public", "private"}:
            raise ValueError("Yalnızca active ve redacted memory embedding'e alınabilir")
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO memory_embeddings(memory_id,model_name,dimension,vector_version,vector_json,created_at) VALUES(?,?,?,?,?,?)",
                (memory_id, str(model_name)[:200], len(vector), str(vector_version)[:80], json.dumps(vector), utc_now()),
            )

    def embedding_vectors(self) -> dict[str, list[float]]:
        rows = self._db.execute("SELECT memory_id, vector_json FROM memory_embeddings WHERE vector_json IS NOT NULL").fetchall()
        return {row["memory_id"]: list(map(float, json.loads(row["vector_json"]))) for row in rows}

    def stats(self) -> dict[str, int]:
        suppressed = self._db.execute(
            "SELECT COUNT(*) FROM memory_suppressions WHERE active=1"
        ).fetchone()[0]
        result = {"total": self._db.execute("SELECT COUNT(*) FROM memories").fetchone()[0],
                  "active": self._db.execute(
                      "SELECT COUNT(*) FROM memories m WHERE m.status='active' AND NOT EXISTS "
                      "(SELECT 1 FROM memory_suppressions s WHERE s.memory_id=m.id AND s.active=1)"
                  ).fetchone()[0],
                  "suppressed": suppressed,
                  "pending": self._db.execute("SELECT COUNT(*) FROM memory_proposals WHERE status='pending'").fetchone()[0]}
        result.update({category: self._db.execute("SELECT COUNT(*) FROM memories WHERE category=?", (category,)).fetchone()[0] for category in sorted(self.CATEGORIES)})
        return result

    @staticmethod
    def _fernet(key: str | bytes) -> Any:
        try:
            from cryptography.fernet import Fernet
        except ImportError as exc:
            raise RuntimeError("Şifreli memory export için 'memory-crypto' extra kurulmalı.") from exc
        raw = key.encode() if isinstance(key, str) else bytes(key)
        # A passphrase is deterministically converted to a Fernet key; callers
        # do not need to persist a separate encryption key file.
        if len(raw) != 44:
            raw = base64.urlsafe_b64encode(hashlib.sha256(raw).digest())
        return Fernet(raw)

    def export_file(self, target: Path, *, encryption_key: str | bytes | None = None,
                    include_archived: bool = False, actor: str = "user") -> Path:
        if target.exists() and target.is_symlink():
            raise ValueError("Export hedefi symlink olamaz")
        statuses = ("active", "superseded", "archived") if include_archived else ("active",)
        placeholders = ",".join("?" for _ in statuses)
        memories = [dict(row) for row in self._db.execute(
            f"SELECT * FROM memories WHERE status IN ({placeholders})", statuses
        ).fetchall()]
        proposals = [dict(row) for row in self._db.execute("SELECT * FROM memory_proposals").fetchall()]
        payload = {"version": 1, "exported_at": utc_now(), "memories": memories, "proposals": proposals}
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        if encryption_key is not None:
            raw = b"DARWIN-MEMORY-ENC1\n" + self._fernet(encryption_key).encrypt(raw)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        try:
            target.chmod(0o600)
        except OSError:
            pass
        with self._db:
            self._event(None, "export", actor, str(target), {"count": len(memories), "encrypted": encryption_key is not None})
        return target

    def import_file(self, source: Path, *, encryption_key: str | bytes | None = None,
                    actor: str = "user") -> dict[str, int]:
        if source.is_symlink():
            raise ValueError("Import kaynağı symlink olamaz")
        raw = source.read_bytes()
        if raw.startswith(b"DARWIN-MEMORY-ENC1\n"):
            if encryption_key is None:
                raise ValueError("Şifreli memory import için encryption key gerekli")
            raw = self._fernet(encryption_key).decrypt(raw.split(b"\n", 1)[1])
        payload = json.loads(raw.decode("utf-8"))
        imported = skipped = 0
        for item in payload.get("memories", []):
            if not isinstance(item, dict) or not item.get("id"):
                continue
            if self._db.execute("SELECT 1 FROM memories WHERE id=? OR (normalized_content=? AND scope_type=? AND scope_id=?)",
                                (item["id"], self.normalize(str(item.get("content", ""))),
                                 str(item.get("scope_type", "workspace")), str(item.get("scope_id", "")))).fetchone():
                skipped += 1
                continue
            status = str(item.get("status", "active"))
            if status not in {"active", "superseded", "archived"}:
                status = "active"
            self.create_memory(
                category=str(item["category"]), layer=str(item["layer"]), kind=str(item.get("kind", "import")),
                scope_type=str(item["scope_type"]), scope_id=str(item["scope_id"]), title=str(item["title"]),
                content=str(item["content"]), confidence=float(item.get("confidence", 1.0)),
                importance=int(item.get("importance", 1)), sensitivity=str(item.get("sensitivity", "private")),
                status=status, source_session_id=item.get("source_session_id"),
                source_record_ids=tuple(item.get("source_record_ids", ())), actor=actor, source="import",
            )
            imported += 1
        with self._db:
            self._event(None, "import", actor, str(source), {"imported": imported, "skipped": skipped})
        return {"imported": imported, "skipped": skipped}

    def close(self) -> None:
        self._db.close()

    def __del__(self) -> None:
        try:
            self._db.close()
        except (AttributeError, sqlite3.ProgrammingError):
            pass
