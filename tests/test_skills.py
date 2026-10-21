import tempfile
import unittest
from pathlib import Path

from core.skills import SkillRegistry


class SkillRegistryTests(unittest.TestCase):
    def test_indexes_frontmatter_without_running_skill_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "skills"
            skill = root / "example-skill"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(
                "---\nname: example-skill\ndescription: Analyze example code safely.\n---\n"
                "# Workflow\nThis body is loaded only explicitly.\n",
                encoding="utf-8",
            )
            (skill / "run.py").write_text("raise RuntimeError('must not run')", encoding="utf-8")
            registry = SkillRegistry([root])
            self.assertEqual(registry.index(), 1)
            matches = registry.search("analyze example code")
            self.assertEqual(matches[0].name, "example-skill")
            self.assertIn("Workflow", registry.load(matches[0]))

    def test_security_profile_requires_explicit_topic_and_scopes_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scientific = root / "scientific-agent-skills" / "skills" / "analysis"
            cyber = root / "Anthropic-Cybersecurity-Skills" / "skills" / "analysis"
            for path, name, description in (
                (scientific, "science-analysis", "Analyze research literature and code."),
                (cyber, "cyber-analysis", "Analyze security threats and malware safely."),
            ):
                path.mkdir(parents=True)
                (path / "SKILL.md").write_text(
                    f"---\nname: {name}\ndescription: {description}\n---\nBody\n",
                    encoding="utf-8",
                )
            registry = SkillRegistry([root / "scientific-agent-skills" / "skills", root / "Anthropic-Cybersecurity-Skills" / "skills"])
            registry.index()
            profile = registry.profile_for("siber güvenlik threat analizi")
            self.assertEqual(profile.name, "cybersecurity")
            matches = registry.search("security threat", sources=profile.sources)
            self.assertEqual([item.source for item in matches], ["Anthropic-Cybersecurity-Skills"])
            self.assertIsNone(registry.profile_for("Python dosyasını düzelt"))

    def test_external_skill_symlink_is_not_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "skills"
            root.mkdir()
            outside = Path(directory) / "outside.md"
            outside.write_text("---\nname: outside\ndescription: leak\n---\n", encoding="utf-8")
            (root / "SKILL.md").symlink_to(outside)
            registry = SkillRegistry([root])
            self.assertEqual(registry.index(), 0)

    def test_browser_profile_routes_to_browser_use_pack(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            browser = root / "browser-use" / "skills" / "browser"
            browser.mkdir(parents=True)
            (browser / "SKILL.md").write_text(
                "---\nname: browser\ndescription: Use browser automation safely.\n---\nReference only.\n",
                encoding="utf-8",
            )
            registry = SkillRegistry([root / "browser-use" / "skills"])
            registry.index()
            self.assertEqual(registry.profile_for("browser ile siteyi aç").name, "browser")

    def test_source_counts_expose_repository_integration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "scientific-agent-skills" / "skills" / "one"
            second = root / "Anthropic-Cybersecurity-Skills" / "skills" / "two"
            first.mkdir(parents=True)
            second.mkdir(parents=True)
            for path, name in ((first / "SKILL.md", "one"), (second / "SKILL.md", "two")):
                path.write_text(f"---\nname: {name}\ndescription: usable skill\n---\nbody\n", encoding="utf-8")
            registry = SkillRegistry([root / "scientific-agent-skills" / "skills", root / "Anthropic-Cybersecurity-Skills" / "skills"])
            registry.index()
            self.assertEqual(registry.source_counts(), {
                "Anthropic-Cybersecurity-Skills": 1,
                "scientific-agent-skills": 1,
            })

    def test_search_uses_whole_tokens_not_substrings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "skills"
            skill = root / "graph"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(
                "---\nname: graph\ndescription: Graph visualization reference.\n---\nbody\n",
                encoding="utf-8",
            )
            registry = SkillRegistry([root])
            registry.index()
            self.assertEqual(registry.search("Graphy ile ilişkileri göster"), [])
            self.assertEqual(registry.search("graph visualization")[0].name, "graph")


if __name__ == "__main__":
    unittest.main()
