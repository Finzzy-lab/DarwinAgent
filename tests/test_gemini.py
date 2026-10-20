import unittest
from unittest.mock import patch

from core.gemini import GeminiClient


class GeminiCatalogTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
