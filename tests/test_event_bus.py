import json
import queue
import tempfile
import unittest
from pathlib import Path

from core.event_bus import EventBus
from core.events import AgentEvent


class EventBusTests(unittest.TestCase):
    def test_emits_ordered_envelopes_to_subscriber_and_log(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "events.jsonl"
            bus = EventBus("session-1", log_path=log_path)
            subscription = bus.subscribe()
            bus.emit(AgentEvent("decision", {"risk_level": "low"}))
            bus.emit(AgentEvent("completed", {"answer": "ok"}))

            first = subscription.queue.get_nowait()
            second = subscription.queue.get_nowait()
            self.assertEqual([first["id"], second["id"]], [1, 2])
            self.assertEqual(bus.replay()[1]["kind"], "completed")
            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(json.loads(lines[0])["session_id"], "session-1")
            subscription.close()

    def test_slow_subscriber_is_bounded(self):
        bus = EventBus("session-1")
        subscription = bus.subscribe(max_queue=1)
        bus.emit(AgentEvent("step", {"step": 1}))
        bus.emit(AgentEvent("step", {"step": 2}))
        event = subscription.queue.get_nowait()
        self.assertEqual(event["data"]["step"], 2)
        with self.assertRaises(queue.Empty):
            subscription.queue.get_nowait()
        subscription.close()

    def test_subscribe_with_replay_closes_the_replay_gap(self):
        bus = EventBus("session-1")
        bus.emit(AgentEvent("before", {}))
        subscription, replay = bus.subscribe_with_replay()
        bus.emit(AgentEvent("after", {}))
        self.assertEqual([item["kind"] for item in replay], ["before"])
        self.assertEqual(subscription.queue.get_nowait()["kind"], "after")
        subscription.close()


if __name__ == "__main__":
    unittest.main()
