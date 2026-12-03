import importlib.util
import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release_version.py"
SPEC = importlib.util.spec_from_file_location("darwin_release_version", SCRIPT)
assert SPEC and SPEC.loader
release_version = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release_version)


class VersionMetadataTests(unittest.TestCase):
    def test_next_version_supports_patch_and_minor_transitions(self):
        self.assertEqual(release_version.next_version("0.7.27", minor=False), "0.7.28")
        self.assertEqual(release_version.next_version("0.7.27", minor=True), "0.8.0")

    def test_active_metadata_uses_package_version(self):
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        version = re.search(r'^version\s*=\s*"([^"]+)"$', pyproject, re.MULTILINE).group(1)

        self.assertIn(f"# Darwin-Agent v{version}", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertIn(f'Mevcut sürüm: **{version}**.', (ROOT / "DARWIN_CONTEXT.md").read_text(encoding="utf-8"))
        self.assertIn(f'"version": "{version}"', (ROOT / "integrations/vscode/package.json").read_text(encoding="utf-8"))
        self.assertIn(f'DARWIN_VERSION = "{version}"', (ROOT / "ui/cli.py").read_text(encoding="utf-8"))
        self.assertIn(f'"version": "{version}"', (ROOT / "core/mcp.py").read_text(encoding="utf-8"))
        self.assertIn(f'version="{version}"', (ROOT / "web/server.py").read_text(encoding="utf-8"))

        env_header = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()[0]
        self.assertEqual(env_header, f"# Darwin v{version} - never commit the real .env file")

        package = json.loads((ROOT / "integrations/vscode/package.json").read_text(encoding="utf-8"))
        self.assertEqual(package["version"], version)


if __name__ == "__main__":
    unittest.main()
