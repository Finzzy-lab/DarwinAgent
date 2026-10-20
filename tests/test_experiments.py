import tempfile
import unittest
from pathlib import Path

from core.experiments import ExperimentStore


class ExperimentTests(unittest.TestCase):
    def test_strategy_requires_evidence_before_promotion_and_can_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ExperimentStore(Path(directory))
            item = store.propose("test-first", "Her değişiklikten önce testleri çalıştır")
            with self.assertRaises(ValueError):
                store.promote(item.id)
            for score in (0.8, 0.9, 0.85):
                store.observe(item.id, score)
            promoted = store.promote(item.id)
            self.assertEqual(promoted.status, "promoted")
            self.assertIn("test-first", store.context())
            self.assertEqual(store.rollback(item.id).status, "rolled_back")


if __name__ == "__main__":
    unittest.main()
