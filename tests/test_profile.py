import json
import tempfile
import unittest
from pathlib import Path

from core.evaluation import EvaluationStore
from core.learning import LearningEngine
from core.user_profile import UserProfile


class ProfileTests(unittest.TestCase):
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

    def test_evaluation_summary_is_bounded_and_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            store = EvaluationStore(Path(directory))
            store.record(session_id="s", request="test", success=True, model="m", steps=1, tool_calls=2)
            store.record(session_id="s", request="broken", success=False, model="m", steps=2, tool_calls=3, errors=1)
            self.assertEqual(store.summary(), {"total": 2, "successes": 1, "failures": 1, "success_rate": 0.5})


if __name__ == "__main__":
    unittest.main()
