import tempfile
import unittest
from pathlib import Path

from core.worktrees import WorktreeManager


class WorktreeTests(unittest.TestCase):
    def test_non_git_workspace_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeError):
                WorktreeManager(Path(directory)).create("task")

    def test_invalid_name_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = WorktreeManager(Path(directory))
            with self.assertRaises(RuntimeError):
                manager.create("!!!")


if __name__ == "__main__":
    unittest.main()
