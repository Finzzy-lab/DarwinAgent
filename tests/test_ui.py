import tempfile
import unittest
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from core.decision import DecisionEngine

from prompt_toolkit.document import Document

from ui.cli import COMMAND_COMPLETER, analyze_only, choose_saved_or_new, result_lines, show_decision, show_event, show_memory, show_skills, show_startup_dashboard, show_tools
from core.config import Settings
from core.events import AgentEvent


class _Provider:
    def list_models(self):
        raise AssertionError("Kayıtlı model varken katalog çağrılmamalı")


class UiModelSelectionTests(unittest.TestCase):
    def test_list_and_read_results_are_visible_instead_of_count_only(self):
        output = "core/a.py\ncore/b.py\ncore/c.py\ncore/d.py"
        self.assertEqual(result_lines("list_files", output), output.splitlines())
        self.assertEqual(result_lines("read_file", output), output.splitlines())

    def test_full_output_has_a_safe_display_bound(self):
        output = "\n".join(f"line-{i}" for i in range(1002))
        rendered = result_lines("read_file", output)
        self.assertEqual(len(rendered), 1001)
        self.assertIn("güvenli çıktı sınırı", rendered[-1])

    def test_rich_mode_does_not_print_streamed_delta_twice(self):
        import ui.cli as ui
        previous = ui.console
        try:
            ui.console = object()
            with redirect_stdout(StringIO()) as output:
                show_event(AgentEvent("assistant_delta", {"text": "Selam"}))
                show_event(AgentEvent("completed", {}))
            self.assertEqual(output.getvalue(), "")
        finally:
            ui.console = previous

    def test_saved_model_skips_catalog_request(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(api_key="", workspace=Path(directory), model="saved-model")
            self.assertEqual(choose_saved_or_new(settings, _Provider()), "saved-model")

    def test_analyze_only_emits_machine_readable_decision(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(analyze_only("testleri çalıştır"), 0)

    def test_slash_command_completer_lists_all_and_filters(self):
        all_commands = [item.text for item in COMMAND_COMPLETER.get_completions(Document("/"), None)]
        memory_commands = [item.text for item in COMMAND_COMPLETER.get_completions(Document("/mem"), None)]
        self.assertGreater(len(all_commands), 10)
        self.assertTrue(memory_commands)
        self.assertTrue(all(item.startswith("/mem") for item in memory_commands))
        self.assertIn("/memory", all_commands)

    def test_show_decision_uses_runtime_without_provider_call(self):
        class Runtime:
            def analyze_task(self, prompt):
                return DecisionEngine().analyze(prompt)

        output = StringIO()
        with redirect_stdout(output):
            show_decision(Runtime(), "testleri çalıştır")
        self.assertIn("kodlama", output.getvalue())
        self.assertIn("run_terminal", output.getvalue())

    def test_show_memory_uses_local_context(self):
        class Memory:
            def context_for(self, query):
                return f"memory:{query}"

        class Runtime:
            memory = Memory()

        output = StringIO()
        with redirect_stdout(output):
            show_memory(Runtime(), "Python")
        self.assertIn("memory:Python", output.getvalue())

    def test_show_tools_renders_registered_catalog(self):
        class Tools:
            def declarations(self):
                return [{"name": "read_file", "description": "Dosya okur"}]

        class Runtime:
            tools = Tools()

        output = StringIO()
        with redirect_stdout(output):
            show_tools(Runtime())
        self.assertIn("read_file", output.getvalue())
        self.assertIn("Dosya okur", output.getvalue())

    def test_show_skills_renders_indexed_metadata(self):
        class Skill:
            name = "research"
            source = "scientific-agent-skills"
            description = "Scientific research workflow"

        class Registry:
            skills = (Skill(),)

        class Runtime:
            skill_registry = Registry()

        output = StringIO()
        with redirect_stdout(output):
            show_skills(Runtime())
        self.assertIn("research", output.getvalue())
        self.assertIn("scientific-agent-skills", output.getvalue())

    def test_startup_dashboard_contains_capabilities(self):
        class Tools:
            def declarations(self):
                return [{"name": "read_file"}]

        class Skills:
            skills = ()

            def source_counts(self):
                return {}

        class Memory:
            def counts(self):
                return {"conversations": 2}

        class Agent:
            current_plan = None

        class Runtime:
            model = "test-model"
            tools = Tools()
            skill_registry = Skills()
            memory = Memory()
            agent = Agent()

        settings = Settings(api_key="", workspace=Path("/tmp"))
        output = StringIO()
        with redirect_stdout(output):
            show_startup_dashboard(settings, Runtime())
        text = output.getvalue()
        self.assertIn("test-model", text)
        self.assertIn("read_file", text)


if __name__ == "__main__":
    unittest.main()
