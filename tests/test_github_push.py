import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("darwin_github_push", ROOT / "scripts/github_push.py")
assert SPEC and SPEC.loader
github_push = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(github_push)


class GithubPushTests(unittest.TestCase):
    def test_only_github_remotes_are_recognized(self):
        self.assertTrue(github_push.is_github_url("https://github.com/Finzzy-lab/DarwinAgent.git"))
        self.assertTrue(github_push.is_github_url("git@github.com:Finzzy-lab/DarwinAgent.git"))
        self.assertFalse(github_push.is_github_url("https://gitlab.com/example/project.git"))


if __name__ == "__main__":
    unittest.main()
