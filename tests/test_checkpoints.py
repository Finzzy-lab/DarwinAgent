import tempfile
import unittest
from pathlib import Path

from core.checkpoints import CheckpointStore
from core.tools import ToolRegistry


class CheckpointTests(unittest.TestCase):
    def test_checkpoint_excludes_sensitive_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".env").write_text("API_KEY=secret", encoding="utf-8")
            (root / "safe.txt").write_text("safe", encoding="utf-8")
            store = CheckpointStore(root)
            info = store.create("safe snapshot")
            self.assertIn("safe.txt", info.files)
            self.assertNotIn(".env", info.files)
    def test_checkpoint_restores_existing_and_new_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "main.py"
            source.write_text("before\n", encoding="utf-8")
            store = CheckpointStore(root)
            checkpoint = store.create("test", [source, root / "new.py"])
            source.write_text("after\n", encoding="utf-8")
            (root / "new.py").write_text("created\n", encoding="utf-8")
            store.restore(checkpoint.id)
            self.assertEqual(source.read_text(encoding="utf-8"), "before\n")
            self.assertFalse((root / "new.py").exists())

    def test_write_tool_returns_checkpoint_and_can_rollback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry = ToolRegistry(root, lambda _: True, terminal_sandbox=False)
            result = registry.execute("write_file", {"path": "new.py", "content": "print(1)\n"})
            self.assertIn("checkpoint=", result["result"])
            checkpoint_id = result["result"].split("checkpoint=", 1)[1].rstrip(")")
            diff = registry.execute("checkpoint_diff", {"checkpoint_id": checkpoint_id})
            self.assertIn("new.py", diff["result"])
            rollback = registry.execute("rollback_checkpoint", {"checkpoint_id": checkpoint_id})
            self.assertIn("result", rollback)
            self.assertFalse((root / "new.py").exists())


if __name__ == "__main__":
    unittest.main()
