import json
import tempfile
import unittest
from pathlib import Path

from core.evaluation import EvaluationStore
from core.learning import LearningEngine
from core.user_profile import UserProfile
from core.memory_repository import MemoryRepository


class ProfileTests(unittest.TestCase):
    def test_repository_backed_profile_is_single_source_and_supersedes_updates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = MemoryRepository(root / ".darwin" / "memory")
            profile = UserProfile(root / ".darwin" / "profile", root, repository=repository)

            first = profile.upsert("communication.answer_style", "kısa", confirm=True)
            second = profile.upsert("communication.answer_style", "detaylı", confirm=True)

            self.assertEqual(profile.list()[0]["value"], "detaylı")
            self.assertEqual(profile.context(scope="user").count("communication.answer_style"), 1)
            self.assertEqual(repository.get(first.id).status, "superseded")
            self.assertEqual(repository.get(second.id).status, "active")

            profile.forget(second.id)
            self.assertEqual(profile.list(), [])
            self.assertEqual(repository.get(second.id).status, "forgotten")

            reopened = UserProfile(root / ".darwin" / "profile", root, repository=repository)
            self.assertEqual(reopened.list(), [])

    def test_explicit_learning_is_persisted_and_forgettable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = UserProfile(root / ".darwin" / "profile", root)
            learning = LearningEngine(profile, root)
            found = learning.observe_user_input("Bundan sonra kısa cevap ver ve önce testleri çalıştır")
            self.assertEqual(len(found), 2)
            self.assertEqual(len(profile.list()), 2)
            profile.forget(found[0].id)
            self.assertEqual(len(profile.list()), 1)

    def test_concrete_user_facts_are_saved_without_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = UserProfile(root / ".darwin" / "profile", root)
            learning = LearningEngine(profile, root)
            found = learning.observe_user_input(
                "Benim adım Deniz. Ankara'da yaşıyorum. Yazılım mühendisi olarak çalışıyorum."
            )
            self.assertEqual(len(found), 3)
            values = {(item["key"], item["value"]) for item in profile.list()}
            self.assertIn(("identity.name", "Deniz"), values)
            self.assertIn(("identity.location", "Ankara"), values)
            self.assertIn(("identity.occupation", "Yazılım mühendisi"), values)
            self.assertTrue(all(item["source"] == "explicit" for item in profile.list()))

    def test_evaluation_summary_is_bounded_and_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvaluationStore(Path(directory))
            store.record(session_id="s", request="test", success=True, model="m", steps=1, tool_calls=2)
            store.record(session_id="s", request="broken", success=False, model="m", steps=2, tool_calls=3, errors=1)
            self.assertEqual(store.summary(), {"total": 2, "successes": 1, "failures": 1, "success_rate": 0.5})


if __name__ == "__main__":
    unittest.main()
