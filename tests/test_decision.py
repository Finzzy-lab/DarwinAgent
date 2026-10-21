import unittest
import tempfile
from pathlib import Path

from core.decision import DecisionEngine
from core.memory import LocalMemoryStore
from core.skills import SkillRegistry


class DecisionEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = DecisionEngine()

    def test_plain_question_has_no_tools(self):
        decision = self.engine.analyze("Python nedir?")
        self.assertEqual(decision.mode, "answer")
        self.assertEqual(decision.selected_tools, ())
        self.assertFalse(decision.requires_approval)

    def test_project_inspection_gets_read_only_listing(self):
        decision = self.engine.analyze("Projeyi incele")
        self.assertEqual(decision.selected_tools, ("list_files", "read_file"))
        self.assertFalse(decision.requires_approval)

    def test_file_search_gets_read_only_search_tool(self):
        decision = self.engine.analyze("Koddaki TODO ifadelerini bul")
        self.assertIn("search_files", decision.selected_tools)
        self.assertFalse(decision.requires_approval)

    def test_code_task_gets_scoped_tools_and_approval(self):
        decision = self.engine.analyze("Projeyi incele, testleri çalıştır ve hataları düzelt")
        self.assertEqual(decision.mode, "plan")
        self.assertEqual(decision.selected_tools, ("read_file", "edit_file", "write_file", "run_terminal"))
        self.assertEqual(decision.risk_level, "high")
        self.assertTrue(decision.requires_approval)

    def test_research_task_is_marked_for_grounding(self):
        decision = self.engine.analyze("Gemini modelleri hakkında güncel araştırma yap")
        self.assertEqual(decision.task_type, "araştırma")
        self.assertEqual(decision.selected_tools, ())
        self.assertTrue(decision.network_access)
        self.assertFalse(decision.sandbox_required)

    def test_coding_task_selects_project_memory_and_sandbox(self):
        decision = self.engine.analyze("testleri çalıştır ve hataları düzelt")
        self.assertTrue(decision.sandbox_required)
        self.assertFalse(decision.network_access)
        self.assertIn("projects", decision.memory_categories)

    def test_browser_task_is_networked_and_approval_bound(self):
        decision = DecisionEngine().analyze("browser ile docs.python.org sitesini aç ve ara")
        self.assertIn("browser_task", decision.selected_tools)
        self.assertTrue(decision.network_access)
        self.assertTrue(decision.requires_approval)

    def test_web_search_routes_to_browser_task(self):
        decision = DecisionEngine().analyze("web'de ara ve güncel kaynakları bul")
        self.assertIn("browser_task", decision.selected_tools)
        self.assertTrue(decision.network_access)
        self.assertEqual(decision.task_type, "araştırma")

    def test_live_youtube_lookup_routes_to_browser_task(self):
        decision = DecisionEngine().analyze("youtube.com adresinde Dogukan Adal'ın kanal abonesi kaç?")
        self.assertIn("browser_task", decision.selected_tools)
        self.assertTrue(decision.network_access)
        self.assertEqual(decision.task_type, "araştırma")

    def test_generic_task_does_not_fallback_to_cybersecurity_skills(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cyber = root / "Anthropic-Cybersecurity-Skills" / "skills" / "graph"
            cyber.mkdir(parents=True)
            (cyber / "SKILL.md").write_text(
                "---\nname: graph-security\ndescription: graph visualization for threat analysis\n---\nunsafe reference\n",
                encoding="utf-8",
            )
            registry = SkillRegistry([root / "Anthropic-Cybersecurity-Skills" / "skills"])
            registry.index()
            decision = DecisionEngine(registry).analyze("Graphy ile ilişkileri göster")
            self.assertEqual(decision.skills, ())

    def test_decision_reads_matching_feedback_without_an_llm(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = LocalMemoryStore(Path(directory))
            memory.save_feedback("s", "testleri çalıştır yaklaşımı başarılı", positive=True)
            decision = DecisionEngine(memory=memory).analyze("testleri çalıştır")
            self.assertEqual(decision.feedback_signals[0]["outcome"], "positive")
            self.assertIn("geri bildirim", " ".join(decision.reasons))

    def test_negative_feedback_makes_matching_decision_more_cautious(self):
        with tempfile.TemporaryDirectory() as directory:
            memory = LocalMemoryStore(Path(directory))
            memory.save_feedback("session-1", "testleri çalıştır yaklaşımı başarısız", positive=False)
            decision = DecisionEngine(memory=memory).analyze("testleri çalıştır")
            self.assertEqual(decision.mode, "plan")
            self.assertIn("olumsuz", " ".join(decision.reasons))
            self.assertTrue(decision.requires_approval)


if __name__ == "__main__":
    unittest.main()
