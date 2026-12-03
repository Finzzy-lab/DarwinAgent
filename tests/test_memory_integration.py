import tempfile
import unittest
from pathlib import Path

from core.memory_repository import MemoryRepository
from core.memory import LocalMemoryStore


class MemoryIntegrationTests(unittest.TestCase):
    """Planın kullanıcıya görünen memory lifecycle sözleşmesini doğrular."""

    def test_proposal_scope_lifecycle_and_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = MemoryRepository(Path(directory) / ".darwin" / "memory")

            workspace_record = repository.create_memory(
                category="projects",
                layer="L2",
                kind="fact",
                scope_type="workspace",
                scope_id=repository.workspace_id,
                title="Test framework",
                content="Bu workspace unittest kullanıyor.",
                confidence=0.95,
                importance=4,
            )
            session_record = repository.create_memory(
                category="conversations",
                layer="L1",
                kind="observation",
                scope_type="session",
                scope_id="session-1",
                title="Session preference",
                content="Bu session kısa cevap tercih ediyor.",
                confidence=0.9,
                importance=3,
            )

            proposal = repository.propose(
                kind="workflow_preference",
                category="strategies",
                layer="L2",
                scope_type="workspace",
                scope_id=repository.workspace_id,
                title="Test first",
                content="Değişikliklerden önce test çalıştırılır.",
                confidence=0.88,
                importance=3,
                reason="İki başarılı görevde gözlendi.",
            )

            # Pending aday model retrieval'ına giremez.
            self.assertEqual(repository.search_memory("first"), [])

            approved = repository.approve(proposal.id)
            self.assertEqual(repository.search_memory("first")[0].id, approved.id)

            # Session scope başka bir session'a sızmaz; workspace kaydı görünür.
            session_results = repository.search_memory("unittest kısa", scope="session-2")
            result_ids = {item.id for item in session_results}
            self.assertIn(workspace_record.id, result_ids)
            self.assertNotIn(session_record.id, result_ids)

            repository.transition(approved.id, "forgotten")
            self.assertFalse(any(item.id == approved.id for item in repository.search_memory("first")))
            repository.transition(approved.id, "active")
            self.assertTrue(any(item.id == approved.id for item in repository.search_memory("first")))

            history = repository.history(approved.id)
            versions = repository.versions(approved.id)
            self.assertEqual([event["event"] for event in history], ["create", "forgotten", "active"])
            self.assertEqual(len(versions), 3)
            self.assertEqual(repository.stats()["pending"], 0)

    def test_plausible_but_fake_fact_needs_approval_and_is_marked_as_reference(self):
        """Memory retention is not fact-checking; approval controls visibility."""
        with tempfile.TemporaryDirectory() as directory:
            store = LocalMemoryStore(Path(directory) / ".darwin" / "memory")
            repository = store.repository
            assert repository is not None
            fake_fact = (
                "Darwin, 2018 yılında Ankara'daki bir üniversitede geliştirilen "
                "ilk açık kaynaklı Türkçe agent projesidir."
            )
            proposal = repository.propose(
                kind="fact",
                category="projects",
                layer="L2",
                scope_type="workspace",
                scope_id=repository.workspace_id,
                title="Darwin proje geçmişi",
                content=fake_fact,
                confidence=0.72,
                importance=2,
                reason="Kullanıcı tarafından sağlanan, doğrulanmamış proje bilgisi.",
            )

            # Sahte bilgi, yalnızca gerçekmiş gibi yazıldığı için görünür olmaz.
            self.assertEqual(repository.search_memory("2018 Ankara agent"), [])

            remembered = repository.approve(proposal.id)
            result = repository.search_memory("2018 Ankara agent")
            self.assertEqual(result[0].id, remembered.id)
            self.assertIn("doğrulanmamış", proposal.reason)
            self.assertEqual(remembered.status, "active")
            context = store.context_for("2018 Ankara agent", categories=("projects",), layers=("L2",))
            self.assertIn("referans", context)
            self.assertIn("Ankara", context)


if __name__ == "__main__":
    unittest.main()
