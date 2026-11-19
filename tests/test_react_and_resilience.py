import tempfile
import unittest
from pathlib import Path

from core.agent import Agent
from core.provider_errors import ProviderHTTPError
from core.rate_limiter import RateLimiter
from core.suggestions import SuggestionStore
from core.tools import ToolRegistry


class ReActProvider:
    def __init__(self):
        self.calls = 0

    def generate(self, model, contents, declarations, **kwargs):
        self.calls += 1
        if self.calls == 1:
            return {"candidates": [{"content": {"parts": [{"functionCall": {
                "name": "update_plan", "args": {"steps": [{"id": "one", "title": "Gözlem", "tool": "read_file"}]}
            }}]}}]}
        if self.calls == 2:
            return {"candidates": [{"content": {"parts": [{"functionCall": {
                "name": "read_file", "args": {"path": "input.txt"}
            }}]}}]}
        if self.calls == 3:
            return {"candidates": [{"content": {"parts": [{"functionCall": {
                "name": "finish_task", "args": {"summary": "Tamamlandı", "success": True, "evidence": ["Plan güncellendi"]}
            }}]}}]}
        return {"candidates": [{"content": {"parts": [{"text": "beklenmeyen"}]}}]}


class ReActTests(unittest.TestCase):
    def test_finish_task_requires_completed_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            agent = Agent(ReActProvider(), "model", ToolRegistry(Path(directory), lambda _: True))
            (Path(directory) / "input.txt").write_text("ok", encoding="utf-8")
            answer = agent.run("input.txt dosyasını oku ve planla")
            self.assertIn("tamamlandı", answer.lower())
            self.assertTrue(agent.current_plan.status in {"completed", "completed_with_errors"})

    def test_rate_limiter_waits_between_calls(self):
        now = [0.0]
        sleeps = []
        limiter = RateLimiter(2.0, clock=lambda: now[0], sleep=lambda value: (sleeps.append(value), now.__setitem__(0, now[0] + value)))
        limiter.wait()
        limiter.wait()
        self.assertEqual(sleeps, [2.0])

    def test_suggestions_are_not_applied_without_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SuggestionStore(Path(directory))
            item = store.propose("memory", "tercih", "kısa cevap", "test")
            self.assertEqual(len(store.pending()), 1)
            store.approve(item.id)
            self.assertEqual(store.pending(), [])

    def test_400_is_not_transient(self):
        self.assertFalse(ProviderHTTPError("test", 400, "bad request").transient)
        self.assertTrue(ProviderHTTPError("test", 429, "quota").transient)

    def test_http_statuses_have_actionable_user_messages(self):
        for status in (400, 401, 403, 404, 408, 409, 413, 415, 422, 429, 500, 501, 502, 503, 504, 599):
            error = ProviderHTTPError("Gemini", status, "provider detail")
            message = error.user_message()
            self.assertIn(f"HTTP {status}", message)
            self.assertIn("Neden:", message)
            self.assertIn("Öneri:", message)
            self.assertIn("Otomatik tekrar:", message)
            self.assertIn("Teknik ayrıntı:", message)
        self.assertIn("yoğunluk", str(ProviderHTTPError("Gemini", 503, "UNAVAILABLE")).lower())


if __name__ == "__main__":
    unittest.main()
