import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.config import Settings
from core.doctor import run_doctor


class DoctorTests(unittest.TestCase):
    def test_doctor_is_offline_and_reports_local_components(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text("GEMINI_API_KEY=test\n", encoding="utf-8")
            if os.name == "posix":
                (root / ".env").chmod(0o600)
            skill_root = root / "skills"
            skill_dir = skill_root / "example"
            skill_dir.mkdir(parents=True)
            (skill_dir / "SKILL.md").write_text(
                "---\nname: example\ndescription: test skill\n---\nbody\n", encoding="utf-8"
            )
            settings = Settings(api_key="test", workspace=root, terminal_sandbox=False, skill_paths=(skill_root,))
            with patch("core.doctor.PublicApiCatalog.load", return_value=3) as load:
                diagnostics = run_doctor(settings)
            load.assert_called_once()
            names = {item.name for item in diagnostics}
            self.assertIn("workspace", names)
            self.assertIn("hafıza izinleri", names)
            self.assertIn("public-apis", names)
            self.assertIn("tools", names)
            self.assertIn("web bağımlılıkları", names)
            self.assertTrue(all(item.ok for item in diagnostics))

    def test_doctor_fails_when_sandbox_is_enabled_without_bwrap(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(api_key="test", workspace=Path(directory), terminal_sandbox=True)
            with patch("core.doctor.shutil.which", return_value=None):
                diagnostics = run_doctor(settings)
            sandbox = next(item for item in diagnostics if item.name == "terminal sandbox")
            self.assertFalse(sandbox.ok)

    def test_doctor_includes_browser_tool_when_browser_use_is_enabled(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(
                api_key="test",
                workspace=Path(directory),
                terminal_sandbox=False,
                browser_use=True,
                browser_allowed_domains=("example.com",),
            )
            with patch("core.doctor.importlib.util.find_spec", return_value=object()), patch(
                "core.doctor.PublicApiCatalog.load", return_value=1
            ):
                diagnostics = run_doctor(settings)
            tools = next(item for item in diagnostics if item.name == "tools")
            self.assertIn("20 araç", tools.detail)


if __name__ == "__main__":
    unittest.main()
