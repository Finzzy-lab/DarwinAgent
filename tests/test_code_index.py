import tempfile
import unittest
from pathlib import Path

from core.code_index import CodeIndex
from core.tools import ToolRegistry


class CodeIndexTests(unittest.TestCase):
    def test_python_ast_symbols_and_query(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("class Service:\n    def run(self):\n        pass\n", encoding="utf-8")
            index = CodeIndex(root)
            rendered = index.render(root, query="run")
            self.assertIn("app.py:2 [function] run", rendered)
            self.assertNotIn("Service", rendered)

    def test_tool_exposes_code_index_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("def main():\n    return 1\n", encoding="utf-8")
            registry = ToolRegistry(root, lambda _: True, terminal_sandbox=False)
            result = registry.execute("inspect_codebase", {})
            self.assertIn("app.py:1 [function] main", result["result"])
            self.assertFalse((root / ".darwin").exists())


if __name__ == "__main__":
    unittest.main()
