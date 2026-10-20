import unittest

from core.decision import DecisionEngine
from core.model_router import ModelRouter


class ModelRouterTests(unittest.TestCase):
    def test_default_route_preserves_single_model_behavior(self):
        decision = DecisionEngine().analyze("Python nedir?")
        route = ModelRouter("gemini-default").select(decision)
        self.assertEqual(route.model, "gemini-default")

    def test_explicit_task_route_is_selected_deterministically(self):
        decision = DecisionEngine().analyze("testleri çalıştır ve düzelt")
        route = ModelRouter("general", {"kodlama": "coding-model"}).select(decision)
        self.assertEqual(route.model, "coding-model")
        self.assertIn("açık route", route.reason)

    def test_invalid_route_is_rejected(self):
        with self.assertRaises(ValueError):
            ModelRouter("valid-model", {"kodlama": "bad model"})


if __name__ == "__main__":
    unittest.main()
