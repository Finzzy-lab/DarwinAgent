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

    def test_bridges_browser_navigation_to_darwin_events(self):
        received = []

        class FakeBus:
            def on(self, pattern, handler):
                self.handler = handler

        class FakeSession:
            def __init__(self):
                self.event_bus = FakeBus()

        class NavigationCompleteEvent:
            def model_dump(self, mode="json"):
                return {"url": "https://www.google.com/search?q=darwin", "status": 200}

        runner = BrowserUseRunner("model", "key", ("www.google.com",), event_sink=received.append)
        session = FakeSession()
        runner._bridge_events(session)
        session.event_bus.handler(NavigationCompleteEvent())
        self.assertEqual(received[0].kind, "browser_navigation")
        self.assertEqual(received[1].kind, "browser_search")
        self.assertEqual(received[2].kind, "web_sources")

    def test_bridges_browser_actions_without_forwarding_typed_text(self):
        received = []

        class FakeBus:
            def on(self, pattern, handler):
                self.handler = handler

        class FakeSession:
            def __init__(self):
                self.event_bus = FakeBus()

        class TypeTextEvent:
            def model_dump(self, mode="json"):
                return {"text": "secret password", "is_sensitive": True, "node": {"id": 1}}

        runner = BrowserUseRunner("model", "key", ("example.com",), event_sink=received.append)
        session = FakeSession()
        runner._bridge_events(session)
        session.event_bus.handler(TypeTextEvent())
        self.assertEqual(received[0].kind, "browser_action")
        self.assertNotIn("secret password", received[0].data)
        self.assertEqual(received[0].data["text_length"], 15)
        self.assertTrue(received[0].data["sensitive"])


if __name__ == "__main__":
    unittest.main()
