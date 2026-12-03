import unittest
import threading
from unittest.mock import patch
from urllib.error import HTTPError
from io import BytesIO

from core.gemini import GeminiClient
from core.retry import RetryCancelled


class GeminiCatalogTests(unittest.TestCase):
    def test_cancel_closes_a_blocking_stream(self):
        client = GeminiClient("test-key", retry_attempts=0)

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
                client.generate_stream("gemini-test", [], [])
            except Exception as exc:  # pragma: no cover - should not be needed
                errors.append(exc)

        with patch("urllib.request.urlopen", return_value=response):
            worker = threading.Thread(target=run)
            worker.start()
            self.assertTrue(response.started.wait(timeout=2))
            client.cancel()
            worker.join(timeout=1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertIsNone(client._active_response)

    def test_cancelled_response_is_closed_and_untracked(self):
        client = GeminiClient("test-key", retry_attempts=0)
        event = threading.Event()
        event.set()
        client.set_cancel_event(event)

        class Response:
            def close(self):
                self.closed = True

        response = Response()
        with patch("urllib.request.urlopen", return_value=response):
            with self.assertRaises(RetryCancelled):
                client._open_response(object())
        self.assertTrue(response.closed)
        self.assertIsNone(client._active_response)

    def test_catalog_paginates_and_keeps_only_text_llms(self):
        client = GeminiClient("test-key", retry_attempts=0)
        pages = [
            {"models": [
                {"name": "models/gemini-2.0-flash", "displayName": "Flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-bad\nINJECT", "displayName": "Bad", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-embedding-001", "displayName": "Embedding", "supportedGenerationMethods": ["generateContent"]},
            ], "nextPageToken": "next"},
            {"models": [
                {"name": "models/gemini-2.0-flash-image", "displayName": "Image", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-2.5-pro", "displayName": "Pro", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemma-3-27b", "displayName": "Gemma", "supportedGenerationMethods": ["generateContent"]},
            ]},
        ]
        client._request = lambda url, query_params=None, **kwargs: pages.pop(0)
        models = client.list_models()
        self.assertEqual([model.model_id for model in models], ["gemini-2.0-flash", "gemini-2.5-pro", "gemma-3-27b"])

    def test_generate_normalises_models_prefix(self):
        client = GeminiClient("test-key", retry_attempts=0)
        captured = {}

        def request(url, **kwargs):
            captured["url"] = url
            return {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

        client._request = request
        client.generate("models/gemini-test", [{"role": "user", "parts": [{"text": "hi"}]}], [])
        self.assertTrue(captured["url"].endswith("/models/gemini-test:generateContent"))

    def test_streaming_emits_text_deltas_and_returns_normalized_response(self):
        client = GeminiClient("test-key", retry_attempts=0)

        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def __iter__(self):
                yield b'data: {"candidates":[{"content":{"parts":[{"text":"Mer"}]}}]}\n'
                yield b'data: {"candidates":[{"content":{"parts":[{"text":"haba"}]}}]}\n'

        emitted = []
        with patch("urllib.request.urlopen", return_value=Response()):
            result = client.generate_stream("gemini-test", [{"role": "user", "parts": [{"text": "hi"}]}], [], on_text=emitted.append)
        self.assertEqual(emitted, ["Mer", "haba"])
        self.assertEqual(result["candidates"][0]["content"]["parts"][0]["text"], "Merhaba")

    def test_streaming_rate_limit_retries_before_emitting_text(self):
        client = GeminiClient("test-key", retry_attempts=1)

        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def __iter__(self):
                yield b'data: {"candidates":[{"content":{"parts":[{"text":"ok"}]}}]}\n'

        emitted = []
        calls = []
        def open_url(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise HTTPError("https://example.test", 429, "rate limited", {"Retry-After": "0"}, BytesIO(b""))
            return Response()

        with patch("urllib.request.urlopen", side_effect=open_url):
            result = client.generate_stream("gemini-test", [{"role": "user", "parts": [{"text": "hi"}]}], [], on_text=emitted.append)
        self.assertEqual(calls, [1, 1])
        self.assertEqual(emitted, ["ok"])
        self.assertEqual(result["candidates"][0]["content"]["parts"][0]["text"], "ok")

    def test_streaming_preserves_thought_signature_on_function_call(self):
        client = GeminiClient("test-key", retry_attempts=0)

        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return None
            def __iter__(self):
                yield b'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"list_files","args":{"path":"core"}},"thoughtSignature":"sig-123"}]}}]}\n'

        with patch("urllib.request.urlopen", return_value=Response()):
            result = client.generate_stream("gemini-3.5-flash-lite", [], [], on_text=lambda _: None)
        part = result["candidates"][0]["content"]["parts"][0]
        self.assertEqual(part["functionCall"]["name"], "list_files")
        self.assertEqual(part["thoughtSignature"], "sig-123")


if __name__ == "__main__":
    unittest.main()
