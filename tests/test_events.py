import unittest
from pathlib import Path

from core.agent import Agent
from core.events import AgentEvent
from core.tools import ToolRegistry


class FakeClient:
    def generate(self, *args, **kwargs):
        return {"candidates": [{"content": {"parts": [{"text": "tamam"}]}}]}


class AgentEventTests(unittest.TestCase):
    def test_core_emits_decision_and_completion_events(self):
        events: list[AgentEvent] = []
        agent = Agent(FakeClient(), "fake", ToolRegistry(Path("."), lambda _: False), event_sink=events.append)
        self.assertEqual(agent.run("Python nedir?"), "tamam")
        self.assertEqual(events[0].kind, "decision")
        self.assertIn("step", [event.kind for event in events])
        self.assertEqual(events[-1].kind, "completed")


if __name__ == "__main__":
    unittest.main()
