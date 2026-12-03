import unittest
import threading
from unittest.mock import patch

from core.openai_compatible import OpenAICompatibleProvider


class FakeProvider(OpenAICompatibleProvider):
    def _request(self, path, method="GET", payload=None):
        if path == "models":
            return {"data": [{"id": "local-model"}]}
        assert payload["model"] == "local-model"
        return {"choices": [{"message": {"content": "ok"}}]}


class OpenAICompatibleProviderTests(unittest.TestCase):
    def test_cancel_closes_a_blocking_stream(self):
        provider = OpenAICompatibleProvider("http://localhost:11434/v1")

        class Response:
            def __init__(self):
                self.started = threading.Event()
                self.release = threading.Event()

            def __enter__(self): return self
            def __exit__(self, *args): return None
            def close(self): self.release.set()
            def __iter__(self):
                self.started.set()
                self.release.wait(timeout=2)
                return
                yield  # pragma: no cover

        response = Response()
        errors = []

        def run():
            try:
                provider.generate_stream("local-chat", [], [])
            except Exception as exc:  # pragma: no cover - should not be needed
                errors.append(exc)

        with patch("urllib.request.urlopen", return_value=response):
            worker = threading.Thread(target=run)
            worker.start()
            self.assertTrue(response.started.wait(timeout=2))
            provider.cancel()
            worker.join(timeout=1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertIsNone(provider._active_response)

    def test_lists_and_generates_with_common_shape(self):
        provider = FakeProvider("http://localhost:11434/v1")
        self.assertEqual(provider.list_models()[0].model_id, "local-model")
        response = provider.generate("local-model", [{"role": "user", "parts": [{"text": "merhaba"}]}], [])
        self.assertEqual(response["candidates"][0]["content"]["parts"][0]["text"], "ok")

    def test_model_picker_excludes_non_text_endpoints(self):
        class CatalogProvider(OpenAICompatibleProvider):
            def _request(self, path, method="GET", payload=None):
                return {"data": [
                    {"id": "local-chat"},
                    {"id": "bad model"},
                    {"id": "text-embedding-3-small"},
                    {"id": "bge-reranker-v2"},
                    {"id": "whisper-1"},
                    {"id": "dall-e-3"},
                    {"id": "gpt-image-1"},
                    {"id": "sora-2"},
                    {"id": "vision-only", "capabilities": {"chat": False}},
                    {"id": "image-model", "modalities": {"output": ["image"]}},
                ]}

        models = CatalogProvider("http://localhost:11434/v1").list_models()
        self.assertEqual([model.model_id for model in models], ["local-chat"])

    def test_tool_call_round_trip_preserves_openai_call_id(self):
        class CaptureProvider(OpenAICompatibleProvider):
            def __init__(self):
                super().__init__("http://localhost:11434/v1")
                self.payload = None

            def _request(self, path, method="GET", payload=None):
                self.payload = payload
                return {"choices": [{"message": {"content": "done"}}]}

        provider = CaptureProvider()
        contents = [
            {"role": "user", "parts": [{"text": "write"}]},
            {"role": "model", "parts": [{"functionCall": {"name": "write_file", "args": {"path": "a", "content": "b"}}}]},
            {"role": "user", "parts": [{"functionResponse": {"name": "write_file", "response": {"result": "ok"}}}]},
        ]
        provider.generate("local-chat", contents, [])
        assistant = provider.payload["messages"][1]
        tool = provider.payload["messages"][2]
        self.assertEqual(assistant["tool_calls"][0]["id"], tool["tool_call_id"])
        self.assertNotIn("content", assistant)

    def test_streaming_emits_text_deltas(self):
        provider = OpenAICompatibleProvider("http://localhost:11434/v1")

        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def __iter__(self):
                yield b'data: {"choices":[{"delta":{"content":"Mer"}}]}\n'
                yield b'data: {"choices":[{"delta":{"content":"haba"}}]}\n'
                yield b'data: [DONE]\n'

        emitted = []
        with patch("urllib.request.urlopen", return_value=Response()):
            result = provider.generate_stream("local-chat", [{"role": "user", "parts": [{"text": "hi"}]}], [], on_text=emitted.append)
        self.assertEqual(emitted, ["Mer", "haba"])
        self.assertEqual(result["candidates"][0]["content"]["parts"][0]["text"], "Merhaba")


if __name__ == "__main__":
    unittest.main()
