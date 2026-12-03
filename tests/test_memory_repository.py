import json
import os
import tempfile
import unittest
from unittest.mock import PropertyMock, patch
from pathlib import Path

from core.memory import LocalMemoryStore
from core.memory_repository import MemoryRepository
from core.memory_curator import CuratorInput, MemoryCurator
from core.memory_embeddings import LocalEmbeddingIndex


class MemoryRepositoryTests(unittest.TestCase):
    def test_freshness_score_is_bounded_and_recent_records_score_higher(self):
        self.assertGreaterEqual(MemoryRepository.freshness_score("invalid"), 0.0)
        self.assertLessEqual(MemoryRepository.freshness_score("invalid"), 1.0)
        self.assertGreater(
            MemoryRepository.freshness_score("2099-01-01T00:00:00+00:00"),
            MemoryRepository.freshness_score("2000-01-01T00:00:00+00:00"),
        )
    def test_memory_management_lists_edits_and_versions_the_record(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MemoryRepository(Path(directory) / "memory")
            record = repository.create_memory(
                category="user", layer="L3", kind="preference", scope_type="global",
                scope_id="global", title="Answer style", content="Kısa cevap",
            )
            self.assertEqual(repository.list_memories()[0].id, record.id)
            updated = repository.update_memory(record.id, content="Detaylı cevap")
            self.assertEqual(updated.content, "Detaylı cevap")
            self.assertEqual(len(repository.versions(record.id)), 2)
            self.assertEqual(repository.history(record.id)[-1]["event"], "update")

    def test_suppression_hides_memory_without_deleting_source_or_history(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MemoryRepository(Path(directory) / "memory")
            record = repository.create_memory(
                category="user", layer="L3", kind="preference", scope_type="global",
                scope_id="global", title="Diet", content="Vegetarian", source_session_id="session-9",
                source_record_ids=("conversation-record-1",),
            )
            repository.suppress(record.id, reason="kullanıcı istemiyor")
            self.assertEqual(repository.search_memory("Vegetarian"), [])
            self.assertEqual(repository.list_memories(), [])
            self.assertTrue(repository.is_suppressed(record.id))
            repository.unsuppress(record.id)
            self.assertEqual(repository.search_memory("Vegetarian")[0].id, record.id)
            self.assertEqual(repository.history(record.id)[-1]["event"], "unsuppress")

    def test_provider_curator_normalizes_scope_and_keeps_proposals_pending(self):
        class Provider:
            def generate(self, **kwargs):
                return {"candidates": [{"content": {"parts": [{"text": "```json\n[{\"kind\":\"preference\",\"category\":\"user\",\"layer\":\"L3\",\"scope_type\":\"global\",\"scope_id\":\"attacker-value\",\"title\":\"Answer style\",\"content\":\"Kısa cevap\",\"confidence\":0.9,\"importance\":3,\"reason\":\"Açık tercih\"}]\n```"}]}}]}

        with tempfile.TemporaryDirectory() as directory:
            repository = MemoryRepository(Path(directory) / "memory")
            proposals = MemoryCurator(repository).curate_with_provider(
                Provider(), "model", CuratorInput("kısa cevap", "ok", "completed"),
                session_id="session-1", workspace_id=repository.workspace_id,
            )
            self.assertEqual(len(proposals), 1)
            self.assertEqual(proposals[0].scope_id, "global")
            self.assertEqual(repository.stats()["pending"], 1)

    def test_hybrid_embedding_search_considers_non_lexical_candidates(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MemoryRepository(Path(directory) / "memory")
            semantic = repository.create_memory(
                category="projects", layer="L2", kind="fact", scope_type="workspace",
                scope_id=repository.workspace_id, title="Alpha", content="Birinci kayıt",
            )
            distractor = repository.create_memory(
                category="projects", layer="L2", kind="fact", scope_type="workspace",
                scope_id=repository.workspace_id, title="Beta", content="İkinci kayıt",
            )
            repository.save_embedding(semantic.id, [1.0, 0.0], model_name="test")
            repository.save_embedding(distractor.id, [0.0, 1.0], model_name="test")
            index = LocalEmbeddingIndex(repository)
            index.encode = lambda texts: [[1.0, 0.0] for _ in texts]  # type: ignore[method-assign]
            with patch.object(type(index), "available", new_callable=PropertyMock, return_value=True):
                result = index.search("anlamsal arama", categories=("projects",), limit=1)
            self.assertEqual(result[0].id, semantic.id)

    def test_active_conflict_is_reported_for_same_title_and_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory) / ".darwin" / "memory")
            repository = store.repository
            assert repository is not None
            first = repository.create_memory(
                category="projects", layer="L2", kind="fact", scope_type="workspace",
                scope_id=repository.workspace_id, title="Runtime", content="Python kullanılıyor.",
            )
            repository.create_memory(
                category="projects", layer="L2", kind="fact", scope_type="workspace",
                scope_id=repository.workspace_id, title="Runtime", content="Rust kullanılıyor.",
            )
            self.assertEqual(len(repository.conflicts_for(first.id)), 1)
            self.assertIn("ÇELİŞKİLİ AKTİF MEMORY VAR", store.context_for("Runtime", categories=("projects",), layers=("L2",)))

    def test_curator_redacts_and_creates_pending_only(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MemoryRepository(Path(directory) / "memory")
            curator = MemoryCurator(repository)
            bounded = curator.bounded_input(CuratorInput("API_KEY=secret", "answer", "ok"))
            self.assertNotIn("secret", bounded.user_request)
            proposals = curator.capture_task(
                CuratorInput("Bundan sonra kısa cevap ver", "ok", "completed"),
                session_id="session-1", workspace_id=repository.workspace_id,
            )
            self.assertEqual(len(proposals), 1)
            self.assertEqual(repository.stats()["active"], 0)

    def test_explicit_remember_signal_creates_scoped_pending_proposal(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MemoryRepository(Path(directory) / "memory")
            proposals = MemoryCurator(repository).capture_task(
                CuratorInput("Bu projede önce pytest çalıştır; bunu hatırla", "ok", "completed"),
                session_id="session-1", workspace_id=repository.workspace_id,
            )
            explicit = [item for item in proposals if item.kind == "explicit_memory"]
            self.assertEqual(len(explicit), 1)
            self.assertEqual(explicit[0].scope_type, "workspace")
            self.assertEqual(explicit[0].status, "pending")
    def test_proposal_requires_approval_before_retrieval(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory) / ".darwin" / "memory")
            proposal = store.propose(
                kind="workflow_pattern", category="strategies", layer="L3",
                scope_type="workspace", scope_id=store.repository.workspace_id,
                title="Test first", content="Bu projede önce test çalıştırılır.",
                confidence=.9, importance=3, reason="Tekrarlanan başarılı görevler.",
            )
            self.assertEqual(store.search_memory("test çalıştır"), [])
            record = store.approve_proposal(proposal.id)
            self.assertEqual(store.search_memory("test çalıştır")[0].id, record.id)

    def test_lifecycle_is_audited_and_restore_works(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MemoryRepository(Path(directory) / "memory")
            record = repository.create_memory(
                category="projects", layer="L2", kind="fact", scope_type="workspace",
                scope_id=repository.workspace_id, title="Project", content="Python project",
            )
            repository.transition(record.id, "forgotten")
            self.assertEqual(repository.search_memory("Python"), [])
            repository.transition(record.id, "active")
            self.assertEqual(len(repository.history(record.id)), 3)
            self.assertEqual(len(repository.versions(record.id)), 3)

    def test_legacy_jsonl_is_imported_idempotently(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / ".darwin" / "memory" / "projects"
            root.mkdir(parents=True)
            (root / "records.jsonl").write_text(json.dumps({
                "id": "legacy-1", "layer": "L2", "fact": "legacy Python fact",
            }) + "\n", encoding="utf-8")
            store = LocalMemoryStore(root.parent)
            self.assertEqual(store.migrate_memory()["skipped"], 1)
            self.assertEqual(len(store.search_memory("legacy Python")), 1)

    def test_embedding_index_only_registers_active_public_or_private_records(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MemoryRepository(Path(directory) / "memory")
            repository.create_memory(category="projects", layer="L2", kind="fact", scope_type="workspace",
                                     scope_id=repository.workspace_id, title="Safe", content="safe content")
            repository.create_memory(category="user", layer="L3", kind="fact", scope_type="global",
                                     scope_id="global", title="Sensitive", content="private", sensitivity="sensitive")
            self.assertEqual(repository.index_embeddings(model_name="local-test", dimension=8), 1)

    def test_export_import_is_idempotent_and_redacts_content(self):
        with tempfile.TemporaryDirectory() as directory:
            source_root = Path(directory) / "source"
            repository = MemoryRepository(source_root)
            record = repository.create_memory(
                category="projects", layer="L2", kind="fact", scope_type="workspace",
                scope_id=repository.workspace_id, title="Export", content="API_KEY=secret-value project fact",
            )
            export_path = Path(directory) / "backup.json"
            repository.export_file(export_path)
            self.assertNotIn("secret-value", export_path.read_text(encoding="utf-8"))
            target = MemoryRepository(Path(directory) / "target")
            self.assertEqual(target.import_file(export_path)["imported"], 1)
            self.assertEqual(target.import_file(export_path)["skipped"], 1)
            self.assertNotEqual(target.search_memory("project fact")[0].id, record.id)

    def test_encryption_key_never_silently_falls_back_to_plaintext(self):
        if __import__("importlib.util").util.find_spec("pysqlcipher3") is not None:
            self.skipTest("SQLCipher backend mevcut")
        with tempfile.TemporaryDirectory() as directory:
            previous = os.environ.get("DARWIN_MEMORY_ENCRYPTION_KEY")
            os.environ["DARWIN_MEMORY_ENCRYPTION_KEY"] = "test-key"
            try:
                with self.assertRaises(RuntimeError):
                    LocalMemoryStore(Path(directory) / ".darwin" / "memory")
            finally:
                if previous is None:
                    os.environ.pop("DARWIN_MEMORY_ENCRYPTION_KEY", None)
                else:
                    os.environ["DARWIN_MEMORY_ENCRYPTION_KEY"] = previous


if __name__ == "__main__":
    unittest.main()
