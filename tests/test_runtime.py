import tempfile
import unittest
from pathlib import Path

from core.config import Settings
from core.runtime import DarwinRuntime


class _Provider:
    def list_models(self):
        return []

    def generate(self, *args, **kwargs):
        return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}


class DarwinRuntimeTests(unittest.TestCase):
    def test_runtime_assembles_core_without_ui_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(api_key="", workspace=Path(directory))
            runtime = DarwinRuntime(settings, _Provider(), "test-model", lambda _: False)
            self.assertEqual(runtime.agent.model, "test-model")
            self.assertTrue(runtime.memory.root.is_dir())
            runtime.set_model("next-model")
            self.assertEqual(runtime.agent.model, "next-model")
            decision = runtime.analyze_task("testleri çalıştır")
            self.assertIn("run_terminal", decision.selected_tools)
            self.assertEqual(runtime.run_task("merhaba"), "ok")
            self.assertIsNotNone(runtime.agent.current_plan)
            self.assertEqual(runtime.agent.current_plan.status, "completed")
            self.assertTrue((Path(directory) / ".darwin" / "task_plan.json").is_file())

    def test_reload_integrations_keeps_runtime_session(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(api_key="", workspace=Path(directory))
            runtime = DarwinRuntime(settings, _Provider(), "test-model", lambda _: False)
            session = runtime.agent.session_id
            skills, apis = runtime.reload_integrations()
            self.assertEqual(session, runtime.agent.session_id)
            self.assertGreaterEqual(skills, 0)
            self.assertGreaterEqual(apis, 0)


if __name__ == "__main__":
    unittest.main()
