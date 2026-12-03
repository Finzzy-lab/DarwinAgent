"""Adapter for OpenAI-compatible and local model endpoints."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
import threading
from typing import Any, Callable

from .gemini import GeminiError, ModelInfo
from .config import validate_model_id
from .retry import RetryCancelled, with_retry
from .provider_errors import ProviderHTTPError
from .rate_limiter import RateLimiter


class OpenAICompatibleProvider:
    """Translate the common Darwin provider shape to Chat Completions."""

    supports_grounding = False

    def __init__(self, base_url: str, api_key: str = "", timeout: int = 90, retry_attempts: int = 2, rate_limiter: RateLimiter | None = None) -> None:
        self.base_url = base_url.rstrip("/")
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

    def _request(self, path: str, method: str = "GET", payload: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            f"{self.base_url}/{path.lstrip('/')}",
            data=json.dumps(payload).encode("utf-8") if payload is not None else None,
            headers=headers,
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
        except (urllib.error.HTTPError, urllib.error.URLError) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                try:
                    detail = exc.read().decode("utf-8", errors="replace")
                finally:
                    exc.close()
            else:
                detail = str(exc)
            if isinstance(exc, urllib.error.HTTPError):
                raise ProviderHTTPError("OpenAI uyumlu", exc.code, detail) from exc
            raise GeminiError(f"OpenAI uyumlu sağlayıcı bağlantı hatası: {detail}") from exc

    def list_models(self) -> list[ModelInfo]:
        data = self._request("models")
        models: list[ModelInfo] = []
        for item in data.get("data", []):
            raw_id = str(item.get("id", "")).strip()
            if not raw_id or not self._is_text_llm(item):
                continue
            try:
                validate_model_id(raw_id)
            except ValueError:
                continue
            models.append(ModelInfo(
                name=f"models/{raw_id}",
                display_name=raw_id,
                description="OpenAI uyumlu metin modeli",
                methods=("generateContent",),
            ))
        return models

    @staticmethod
    def _is_text_llm(item: dict[str, Any]) -> bool:
        """Exclude known non-chat endpoints from provider model pickers."""
        model_id = str(item.get("id", "")).lower()
        description = str(item.get("description", "")).lower()
        excluded = (
            "embedding", "rerank", "reranker", "moderation", "whisper",
            "tts", "text-to-speech", "image-generation", "image_generation",
            "text-embedding", "bge-", "e5-", "dall-e", "gpt-image",
            "imagen", "stable-diffusion", "sdxl", "sora", "musicgen",
        )
        if any(token in model_id or token in description for token in excluded):
            return False
        capabilities = item.get("capabilities")
        if isinstance(capabilities, dict):
            # OpenAI-compatible servers commonly expose one of these flags.
            chat_capability = capabilities.get("chat", capabilities.get("completion"))
            if chat_capability is False:
                return False
        modalities = item.get("modalities")
        if isinstance(modalities, dict):
            outputs = modalities.get("output", modalities.get("outputs", ()))
            if isinstance(outputs, str):
                outputs = (outputs,)
            if outputs and not any(str(value).lower() == "text" for value in outputs):
                return False
        # Some catalogs expose a type/capability field. If present, honor it;
        # missing metadata remains allowed for local Ollama-style catalogs.
        kind = str(item.get("type", "")).lower()
        return kind not in {"embedding", "reranker", "moderation"}

    def generate(
        self,
        model: str,
        contents: list[dict[str, Any]],
        declarations: list[dict[str, Any]],
        system_instruction: str | None = None,
        enable_grounding: bool = False,
    ) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        pending_tool_ids: dict[str, list[str]] = {}
        call_counter = 0
        for content in contents:
            role = "assistant" if content.get("role") == "model" else "user"
            text_parts = [part["text"] for part in content.get("parts", []) if part.get("text")]
            tool_calls = []
            for part in content.get("parts", []):
                call = part.get("functionCall")
                if not call:
                    continue
                call_id = f"darwin_call_{call_counter}"
                call_counter += 1
                name = str(call.get("name", ""))
                pending_tool_ids.setdefault(name, []).append(call_id)
                tool_calls.append({
                    "id": call_id,
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps(call.get("args", {}), ensure_ascii=False)},
                })
            function_parts = [part["functionResponse"] for part in content.get("parts", []) if part.get("functionResponse")]
            if text_parts or tool_calls:
                message: dict[str, Any] = {"role": role}
                if text_parts:
                    message["content"] = "\n".join(text_parts)
                if tool_calls:
                    message["tool_calls"] = tool_calls
                messages.append(message)
            for function in function_parts:
                name = str(function.get("name", ""))
                ids = pending_tool_ids.get(name, [])
                call_id = ids.pop(0) if ids else f"darwin_call_{call_counter}"
                messages.append({
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": name,
                    "content": json.dumps(function.get("response", {}), ensure_ascii=False),
                })

        payload: dict[str, Any] = {"model": model.removeprefix("models/"), "messages": messages}
        if declarations:
            payload["tools"] = [{"type": "function", "function": declaration} for declaration in declarations]
        response = self._request("chat/completions", method="POST", payload=payload)
        message = (response.get("choices") or [{}])[0].get("message", {})
        parts: list[dict[str, Any]] = []
        if message.get("content"):
            parts.append({"text": message["content"]})
        for call in message.get("tool_calls", []):
            function = call.get("function", {})
            try:
                arguments = json.loads(function.get("arguments", "{}"))
            except json.JSONDecodeError:
                arguments = {}
            parts.append({"functionCall": {"name": function.get("name", ""), "args": arguments}})
        return {"candidates": [{"content": {"parts": parts}}]}

    def generate_stream(
        self,
        model: str,
        contents: list[dict[str, Any]],
        declarations: list[dict[str, Any]],
        system_instruction: str | None = None,
        enable_grounding: bool = False,
        on_text: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        """Consume OpenAI-compatible SSE chunks and normalize the result."""
        payload = self._stream_payload(model, contents, declarations, system_instruction)
        payload["stream"] = True
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=json.dumps(payload).encode("utf-8"),
            headers=headers, method="POST",
        )
        text_parts: list[str] = []
        tool_calls: dict[int, dict[str, str]] = {}
        try:
            self.rate_limiter.wait(self._cancel_event)
            response = self._open_response(request)
            try:
                with response:
                    for raw_line in response:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        delta = ((chunk.get("choices") or [{}])[0].get("delta") or {})
                        text = str(delta.get("content") or "")
                        if text:
                            text_parts.append(text)
                            if on_text:
                                on_text(text)
                        for item in delta.get("tool_calls", []) or []:
                            index = int(item.get("index", 0))
                            current = tool_calls.setdefault(index, {"id": "", "name": "", "arguments": ""})
                            current["id"] += str(item.get("id", ""))
                            function = item.get("function") or {}
                            current["name"] += str(function.get("name", ""))
                            current["arguments"] += str(function.get("arguments", ""))
            finally:
                self._clear_response(response)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            exc.close()
            raise ProviderHTTPError("OpenAI uyumlu streaming", exc.code, detail) from exc
        except urllib.error.URLError as exc:
            raise GeminiError(f"OpenAI uyumlu streaming bağlantı hatası: {exc.reason}") from exc
        parts: list[dict[str, Any]] = []
        if text_parts:
            parts.append({"text": "".join(text_parts)})
        for item in sorted(tool_calls.items()):
            data = item[1]
            try:
                arguments = json.loads(data["arguments"] or "{}")
            except json.JSONDecodeError:
                # Preserve malformed JSON so the agent can return a structured
                # tool error to the model instead of silently executing with {}.
                arguments = data["arguments"]
            parts.append({"functionCall": {"name": data["name"], "args": arguments}})
        return {"candidates": [{"content": {"parts": parts}}]}

    @staticmethod
    def _stream_payload(model: str, contents: list[dict[str, Any]], declarations: list[dict[str, Any]], system_instruction: str | None) -> dict[str, Any]:
        messages: list[dict[str, Any]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        pending_tool_ids: dict[str, list[str]] = {}
        counter = 0
        for content in contents:
            role = "assistant" if content.get("role") == "model" else "user"
            text_parts = [part["text"] for part in content.get("parts", []) if part.get("text")]
            tool_calls = []
            for part in content.get("parts", []):
                call = part.get("functionCall")
                if not call:
                    continue
                call_id = f"darwin_call_{counter}"
                counter += 1
                name = str(call.get("name", ""))
                pending_tool_ids.setdefault(name, []).append(call_id)
                tool_calls.append({"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(call.get("args", {}), ensure_ascii=False)}})
            function_parts = [part["functionResponse"] for part in content.get("parts", []) if part.get("functionResponse")]
            if text_parts or tool_calls:
                message: dict[str, Any] = {"role": role}
                if text_parts:
                    message["content"] = "\n".join(text_parts)
                if tool_calls:
                    message["tool_calls"] = tool_calls
                messages.append(message)
            for function in function_parts:
                name = str(function.get("name", ""))
                ids = pending_tool_ids.get(name, [])
                call_id = ids.pop(0) if ids else f"darwin_call_{counter}"
                messages.append({"role": "tool", "tool_call_id": call_id, "name": name, "content": json.dumps(function.get("response", {}), ensure_ascii=False)})
        payload: dict[str, Any] = {"model": model.removeprefix("models/"), "messages": messages}
        if declarations:
            payload["tools"] = [{"type": "function", "function": declaration} for declaration in declarations]
        return payload
