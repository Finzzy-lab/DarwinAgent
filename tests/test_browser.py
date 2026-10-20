import unittest
import sys
import types
from unittest.mock import patch

from core.browser import BrowserUseRunner


class BrowserUseRunnerTests(unittest.TestCase):
    def test_normalises_urls_and_domains(self):
        self.assertEqual(BrowserUseRunner._normalise_domain("https://Docs.Python.org/path"), "docs.python.org")
        runner = BrowserUseRunner("model", "key", ("https://example.com/path",))
        self.assertEqual(runner.allowed_domains, ("example.com",))

    def test_requires_explicit_allowlist_before_importing_optional_dependency(self):
        runner = BrowserUseRunner("gemini-test", "key", ())
        with self.assertRaises(PermissionError):
            runner.run("search")

    def test_runner_executes_and_closes_session_in_same_loop(self):
        state = {"killed": False}

        class FakeProfile:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        class FakeSession:
            def __init__(self, browser_profile):
                self.profile = browser_profile

            async def kill(self):
                state["killed"] = True

        class FakeGoogle:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        class FakeAgent:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            async def run(self, max_steps):
                return "browser result"

        fake_module = types.ModuleType("browser_use")
        fake_module.Agent = FakeAgent
        fake_module.ChatGoogle = FakeGoogle
        fake_module.BrowserProfile = FakeProfile
        fake_module.BrowserSession = FakeSession
        runner = BrowserUseRunner("gemini-test", "key", ("example.com",))
        with patch.dict(sys.modules, {"browser_use": fake_module}):
            self.assertEqual(runner.run("search", ["example.com"]), "browser result")
        self.assertTrue(state["killed"])


if __name__ == "__main__":
    unittest.main()
