import tempfile
import unittest
from pathlib import Path

from core.git_workflow import GitWorkflow


class GitWorkflowTests(unittest.TestCase):
    def test_non_git_workspace_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            workflow = GitWorkflow(Path(directory))
            with self.assertRaises(RuntimeError):
                workflow.log()

    def test_path_escape_is_rejected_before_git_call(self):
        with tempfile.TemporaryDirectory() as directory:
            workflow = GitWorkflow(Path(directory))
            with self.assertRaises(ValueError):
                workflow.commit("test", ["../outside"])


if __name__ == "__main__":
    unittest.main()
