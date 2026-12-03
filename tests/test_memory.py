import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from core.memory import LocalMemoryStore
from core.decision import DecisionEngine


class LocalMemoryStoreTests(unittest.TestCase):
    def test_memory_directories_are_private_on_posix(self):
        if os.name != "posix":
            self.skipTest("Unix permission bits are unavailable")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / ".darwin" / "memory"
            LocalMemoryStore(root)
            self.assertEqual(stat.S_IMODE(root.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(root.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE((root / "user").stat().st_mode), 0o700)

    def test_memory_rejects_symlinked_private_parent(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            workspace = Path(directory)
            (workspace / ".darwin").symlink_to(Path(outside), target_is_directory=True)
            with self.assertRaises(ValueError):
                LocalMemoryStore(workspace / ".darwin" / "memory")

    def test_writes_conversation_and_keeps_categories(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = LocalMemoryStore(root)
            path = store.save_conversation("session-1", "Merhaba", "Merhaba!")
            self.assertEqual(path, root / "conversations" / "records.jsonl")
            record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["session_id"], "session-1")
            self.assertEqual(record["user"], "Merhaba")
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertTrue((root / "projects").is_dir())
            self.assertEqual((root.parent / ".gitignore").read_text(encoding="utf-8"), "*\n!.gitignore\n")

    def test_layered_local_retrieval_is_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            store.save_project_fact("Darwin projesi Python ve Rich CLI kullanıyor", importance=4)
            store.save_user_fact("Kullanıcı kısa Türkçe cevapları tercih ediyor", importance=3)
            store.save_conversation("session-1", "Python projesini hatırla", "Kaydettim")
            matches = store.search("Python projesi", categories=("projects",))
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]["layer"], "L2")
            self.assertIn("Rich", store.context_for("Python projesi"))
            self.assertIn("hatırla", store.context_for("Python projesi hatırla"))

    def test_conversation_reference_context_is_bounded_and_redacted(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            store.save_conversation("session-1", "Python projesindeki test yaklaşımını hatırla", "Önce unittest çalıştırılır.")
            context = store.conversation_context("Python test yaklaşımı", scope="session-2")
            self.assertIn("Geçmiş konuşmalardan ilgili referanslar", context)
            self.assertIn("unittest", context)
            self.assertLessEqual(len(context), 2400)

    def test_explicit_forget_directive_suppresses_matching_memory(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            store.save_user_fact("Kullanıcı Python sever", importance=4)
            matches = store.suppress_matches("Kullanıcı Python sever", scope="session-1")
            self.assertEqual(len(matches), 1)
            self.assertEqual(store.search_memory("Python sever"), [])

    def test_memory_summary_groups_active_records_and_counts_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            store.save_user_fact("Kullanıcı Python sever")
            summary = store.memory_summary()
            self.assertEqual(summary["active"], 1)
            self.assertIn("user", summary["categories"])
            self.assertIn("Kullanıcı Python sever", summary["categories"]["user"][0]["content"])

    def test_equal_relevance_prefers_newer_record(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            store.save_project_fact("aynı arama terimi eski", importance=3)
            store.save_project_fact("aynı arama terimi yeni", importance=3)
            matches = store.search("aynı arama terimi", categories=("projects",), limit=2)
            self.assertEqual(matches[0]["fact"], "aynı arama terimi yeni")

    def test_decision_audit_keeps_routing_explanation(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            decision = DecisionEngine().analyze("testleri çalıştır ve hataları düzelt")
            path = store.save_decision("session-1", decision)
            record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
            self.assertTrue(record["reasons"])
            self.assertEqual(record["skill_profile"], "general")

    def test_decision_audit_records_effective_model_when_given(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            decision = DecisionEngine().analyze("Python nedir?")
            path = store.save_decision("session-1", decision, model="coding-model", route="açık coding route")
            record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["model"], "coding-model")
            self.assertEqual(record["model_route"], "açık coding route")

    def test_organizer_saves_explicit_signals_and_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            paths = store.observe_user_signal("Projede kısa cevapları tercih ediyorum; API_KEY=super-secret")
            self.assertEqual(len(paths), 2)
            user_records = store.records("user")
            project_records = store.records("projects")
            self.assertNotIn("super-secret", json.dumps(user_records + project_records))
            self.assertIn("[REDACTED]", json.dumps(user_records + project_records))

    def test_conversation_records_are_redacted(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            path = store.save_conversation("s", "API_KEY=secret-value", "token: reply-secret")
            record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
            self.assertNotIn("secret-value", json.dumps(record))
            self.assertNotIn("reply-secret", json.dumps(record))

    def test_direct_fact_and_strategy_writes_are_redacted(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            store.save_project_fact("API_KEY=project-secret")
            store.save_user_fact("token=user-secret")
            store.save_strategy("password=strategy-secret")
            records = store.records()
            serialized = json.dumps(records)
            self.assertNotIn("project-secret", serialized)
            self.assertNotIn("user-secret", serialized)
            self.assertNotIn("strategy-secret", serialized)

    def test_explicit_feedback_is_saved_as_local_strategy_signal(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            decision = DecisionEngine().analyze("testleri çalıştır")
            path = store.save_feedback("session-1", "terminal yaklaşımı başarılı", positive=True, decision=decision)
            record = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["outcome"], "positive")
            self.assertEqual(record["layer"], "L3")
            self.assertIn("user-feedback", record["tags"])
            self.assertEqual(record["task_type"], "kodlama")
            self.assertIn("run_terminal", record["selected_tools"])

    def test_counts_are_reported_per_local_category(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory))
            store.save_project_fact("project fact")
            store.save_user_fact("user fact")
            counts = store.counts()
            self.assertEqual(counts["projects"], 1)
            self.assertEqual(counts["user"], 1)
            self.assertEqual(counts["conversations"], 0)


if __name__ == "__main__":
    unittest.main()
