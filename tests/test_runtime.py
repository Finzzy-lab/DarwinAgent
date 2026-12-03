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

    def test_runtime_close_is_idempotent_and_context_manager_closes_resources(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(api_key="", workspace=Path(directory))
            runtime = DarwinRuntime(settings, _Provider(), "test-model", lambda _: False)
            runtime.close()
            runtime.close()
            self.assertTrue(runtime._closed)

        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(api_key="", workspace=Path(directory))
            with DarwinRuntime(settings, _Provider(), "test-model", lambda _: False) as runtime:
                self.assertFalse(runtime._closed)
            self.assertTrue(runtime._closed)

    def test_closed_runtime_rejects_new_operations_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = DarwinRuntime(Settings(api_key="", workspace=Path(directory)), _Provider(), "test-model", lambda _: False)
            runtime.close()
            for operation in (
                lambda: runtime.set_model("next-model"),
                lambda: runtime.set_memory_mode("disabled"),
                lambda: runtime.analyze_task("selam"),
                lambda: runtime.run_task("selam"),
                runtime.reset_section,
                runtime.reload_integrations,
                runtime.memory_settings,
                runtime.list_memories,
                lambda: runtime.search_memory("selam"),
            ):
                with self.assertRaisesRegex(RuntimeError, "Runtime kapalı"):
                    operation()

    def test_runtime_rejects_symlinked_private_workspace_root(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            workspace = Path(directory)
            (workspace / ".darwin").symlink_to(Path(outside), target_is_directory=True)
            with self.assertRaises(ValueError):
                DarwinRuntime(Settings(api_key="", workspace=workspace), _Provider(), "test-model", lambda _: False)

    def test_memory_mode_can_be_changed_for_current_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            runtime = DarwinRuntime(Settings(api_key="", workspace=Path(directory)), _Provider(), "test-model", lambda _: False)
            self.assertEqual(runtime.memory_settings()["memory_mode"], "full")
            self.assertEqual(runtime.set_memory_mode("reference-only"), {"memory_mode": "reference-only"})
            self.assertEqual(runtime.memory_settings()["memory_mode"], "reference-only")
            with self.assertRaises(ValueError):
                runtime.set_memory_mode("unknown")

    def test_persistent_memory_mode_is_loaded_by_next_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            workspace = Path(directory)
            settings = Settings(api_key="", workspace=workspace)
            runtime = DarwinRuntime(settings, _Provider(), "test-model", lambda _: False)
            runtime.set_memory_mode("disabled")
            reopened = DarwinRuntime(settings, _Provider(), "test-model", lambda _: False)
            self.assertEqual(reopened.memory_settings()["memory_mode"], "disabled")
            reopened.set_memory_mode("temporary")
            final = DarwinRuntime(settings, _Provider(), "test-model", lambda _: False)
            self.assertEqual(final.memory_settings()["memory_mode"], "disabled")


if __name__ == "__main__":
    unittest.main()
