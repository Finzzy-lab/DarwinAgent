"""Minimal Gemini REST adapter with dynamic model discovery."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
import threading
from dataclasses import dataclass
from typing import Any, Callable

from .retry import RetryCancelled, with_retry
from .config import validate_model_id
from .provider_errors import ProviderHTTPError
from .rate_limiter import RateLimiter


BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


@dataclass(frozen=True)
class ModelInfo:
    name: str
    display_name: str
    description: str
    methods: tuple[str, ...]

    @property
    def model_id(self) -> str:
        return self.name.removeprefix("models/")

    @property
    def supports_tools(self) -> bool:
        # Gemini exposes function calling through generateContent models. The
        # capability is kept explicit for future provider adapters.
        return "generateContent" in self.methods


class GeminiError(RuntimeError):
    pass


class GeminiClient:
    supports_grounding = True

    def __init__(self, api_key: str, timeout: int = 90, retry_attempts: int = 2, rate_limiter: RateLimiter | None = None) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.retry_attempts = retry_attempts
        self.rate_limiter = rate_limiter or RateLimiter()
        self._cancel_event: threading.Event | None = None
        self._response_lock = threading.Lock()
        self._active_response: Any = None

    def set_cancel_event(self, event: threading.Event) -> None:
        self._cancel_event = event

    def cancel(self) -> None:
        if self._cancel_event is not None:
            self._cancel_event.set()
        with self._response_lock:
            response = self._active_response
        if response is not None:
            response.close()

    def _open_response(self, request: urllib.request.Request) -> Any:
        response = urllib.request.urlopen(request, timeout=self.timeout)
        with self._response_lock:
            self._active_response = response
        if self._cancel_event is not None and self._cancel_event.is_set():
            response.close()
            self._clear_response(response)
            raise RetryCancelled()
        return response

    def _clear_response(self, response: Any) -> None:
        with self._response_lock:
            if self._active_response is response:
                self._active_response = None

    def _request(self, url: str, method: str = "GET", payload: dict[str, Any] | None = None, query_params: dict[str, str] | None = None) -> dict[str, Any]:
        query = urllib.parse.urlencode({"key": self.api_key, **(query_params or {})})
        request = urllib.request.Request(
            f"{url}?{query}",
            data=json.dumps(payload).encode("utf-8") if payload is not None else None,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        def operation() -> dict[str, Any]:
            self.rate_limiter.wait(self._cancel_event)
            response = self._open_response(request)
            try:
                with response:
                    return json.loads(response.read().decode("utf-8"))
            finally:
                self._clear_response(response)

        try:
            return with_retry(operation, self.retry_attempts, cancel_event=self._cancel_event)
        except urllib.error.HTTPError as exc:
            try:
                detail = exc.read().decode("utf-8", errors="replace")
            finally:
                exc.close()
            raise ProviderHTTPError("Gemini", exc.code, detail) from exc
        except urllib.error.URLError as exc:
            raise GeminiError(f"Gemini API bağlantı hatası: {exc.reason}") from exc

    def list_models(self) -> list[ModelInfo]:
        models = []
        page_token: str | None = None
        while True:
            data = self._request(
                f"{BASE_URL}/models",
                query_params={"pageToken": page_token} if page_token else None,
            )
            for item in data.get("models", []):
                methods = tuple(item.get("supportedGenerationMethods", []))
                if "generateContent" not in methods or not self._is_text_llm(item):
                    continue
                raw_name = str(item.get("name", "")).strip()
                try:
                    validate_model_id(raw_name)
                except ValueError:
                    continue
                models.append(ModelInfo(
                    name=raw_name,
                    display_name=item.get("displayName", item.get("name", "")),
                    description=item.get("description", "").strip(),
                    methods=methods,
                ))
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return sorted(models, key=lambda model: model.name)

    @staticmethod
    def _is_text_llm(item: dict[str, Any]) -> bool:
        """Keep conversational Gemini LLMs; exclude non-LLM endpoints.

        ``generateContent`` alone is not sufficient because Gemini's catalog
        also exposes media and embedding endpoints through the same method.
        Model ids are therefore checked for explicit modality suffixes while
        descriptions catch endpoints whose purpose is not encoded in the id.
        """
        name = str(item.get("name", "")).lower()
        label = str(item.get("displayName", "")).lower()
        description = str(item.get("description", "")).lower()
        if not name.startswith(("models/gemini", "models/gemma", "models/chat-bison", "models/text-bison")):
            return False

        model_id = name.removeprefix("models/")
        media_tokens = (
            "embedding", "imagen", "image", "audio", "live", "tts", "speech",
            "video", "veo", "robotics", "transcription", "music",
        )
        if any(re.search(rf"(?:^|[-_]){re.escape(token)}(?:$|[-_])", model_id) for token in media_tokens):
            return False

        non_text_descriptions = (
            "embedding model", "image generation", "video generation",
            "audio generation", "text-to-speech", "speech generation",
            "robotics model", "transcription model",
        )
        searchable = f"{label} {description}"
        return not any(phrase in searchable for phrase in non_text_descriptions)

    def generate(
        self,
        model: str,
        contents: list[dict[str, Any]],
        declarations: list[dict[str, Any]],
        system_instruction: str | None = None,
        enable_grounding: bool = False,
    ) -> dict[str, Any]:
        payload = self._generation_payload(model, contents, declarations, system_instruction, enable_grounding)
        return self._request(f"{BASE_URL}/models/{str(model).removeprefix('models/')}:generateContent", method="POST", payload=payload)

    def generate_stream(
        self,
        model: str,
        contents: list[dict[str, Any]],
        declarations: list[dict[str, Any]],
        system_instruction: str | None = None,
        enable_grounding: bool = False,
        on_text: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """Consume Gemini SSE chunks and return the same normalized response."""
        payload = self._generation_payload(model, contents, declarations, system_instruction, enable_grounding)
        query = urllib.parse.urlencode({"key": self.api_key, "alt": "sse"})
        request = urllib.request.Request(
            f"{BASE_URL}/models/{str(model).removeprefix('models/')}:streamGenerateContent?{query}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        def operation() -> tuple[dict[str, Any], list[str]]:
            self.rate_limiter.wait(self._cancel_event)
            parts: list[dict[str, Any]] = []
            candidate_meta: dict[str, Any] = {}
            emitted: list[str] = []
            response = self._open_response(request)
            try:
                with response:
                    for raw_line in response:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line or not line.startswith("data:"):
                            continue
                        try:
                            chunk = json.loads(line[5:].strip())
                        except json.JSONDecodeError:
                            continue
                        candidate = (chunk.get("candidates") or [{}])[0]
                        candidate_meta.update({key: value for key, value in candidate.items() if key != "content"})
                        for part in candidate.get("content", {}).get("parts", []):
                            if part.get("text"):
                                text = str(part["text"])
                                emitted.append(text)
                                existing = next((item for item in parts if "text" in item), None)
                                if existing is None:
                                    parts.append({"text": text})
                                else:
                                    existing["text"] += text
                            elif part.get("functionCall"):
                                # Gemini 3 attaches the encrypted thoughtSignature
                                # to the same Part. The complete model part must be
                                # replayed verbatim on the next tool-result turn.
                                parts.append(dict(part))
                    return {"candidates": [{"content": {"parts": parts}, **candidate_meta}]}, emitted
            finally:
                self._clear_response(response)

        try:
            result, emitted = with_retry(operation, self.retry_attempts, cancel_event=self._cancel_event)
            if on_text:
                for text in emitted:
                    on_text(text)
            return result
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            exc.close()
            raise ProviderHTTPError("Gemini streaming", exc.code, detail) from exc
        except urllib.error.URLError as exc:
            raise GeminiError(f"Gemini streaming bağlantı hatası: {exc.reason}") from exc

    @staticmethod
    def _generation_payload(
        model: str,
        contents: list[dict[str, Any]],
        declarations: list[dict[str, Any]],
        system_instruction: str | None,
        enable_grounding: bool,
    ) -> dict[str, Any]:
        tools: list[dict[str, Any]] = []
        if declarations:
            tools.append({"function_declarations": declarations})
        if enable_grounding:
            tools.append({"google_search": {}})
        payload: dict[str, Any] = {"contents": contents}
        if system_instruction:
            payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
        if tools:
            payload["tools"] = tools
        return payload
