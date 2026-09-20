"""
Darwin :: core.adapters
--------------------------
Her sağlayıcı lehçesi (OpenAI-uyumlu / Anthropic / Ollama) kendi istek/yanıt
formatını kullanır. Core Engine, tüm konuşmayı TEK bir birleşik (unified)
formatta tutar:

    {"role": "user" | "assistant" | "system" | "tool",
     "content": str,
     "tool_call_id": str | None,
     "name": str | None}

Adaptörlerin görevi bu birleşik formatı sağlayıcının beklediği JSON'a
çevirmek, isteği atmak ve yanıtı tekrar birleşik bir `AdapterResponse`
nesnesine çevirmek. Böylece Core Engine hiçbir zaman sağlayıcıya özel
JSON alanlarıyla uğraşmaz -> sağlayıcı eklemek/çıkarmak Core'u etkilemez.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, List, Optional

from .providers import ProviderConfig, ProviderType


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class AdapterResponse:
    content: str
    tool_calls: List[ToolCall] = field(default_factory=list)
    raw: dict | None = None


class AdapterError(RuntimeError):
    pass


def _post_json(url: str, headers: dict, payload: dict, timeout: float = 120.0) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace") if e.fp else ""
        raise AdapterError(f"HTTP {e.code}: {detail[:500]}") from e
    except urllib.error.URLError as e:
        raise AdapterError(f"Bağlantı hatası: {e.reason}") from e


class BaseChatAdapter:
    def __init__(self, provider: ProviderConfig):
        self.provider = provider

    def send(
        self,
        messages: List[dict],
        model: str,
        tools_schema: Optional[list] = None,
        temperature: float = 0.7,
    ) -> AdapterResponse:
        raise NotImplementedError


class OpenAICompatibleAdapter(BaseChatAdapter):
    """OpenAI, Groq, Mistral, DeepSeek, OpenRouter, LM Studio vb. için."""

    def send(self, messages, model, tools_schema=None, temperature=0.7) -> AdapterResponse:
        url = f"{self.provider.base_url.rstrip('/')}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.provider.api_key:
            headers["Authorization"] = f"Bearer {self.provider.api_key}"
        headers.update(self.provider.extra_headers)

        payload: dict[str, Any] = {
            "model": model,
            "messages": self._to_openai_messages(messages),
            "temperature": temperature,
        }
        if tools_schema:
            payload["tools"] = tools_schema
            payload["tool_choice"] = "auto"

        data = _post_json(url, headers, payload)
        choice = data["choices"][0]["message"]
        content = choice.get("content") or ""
        tool_calls = []
        for tc in choice.get("tool_calls") or []:
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            tool_calls.append(ToolCall(id=tc["id"], name=tc["function"]["name"], arguments=args))
        return AdapterResponse(content=content, tool_calls=tool_calls, raw=data)

    @staticmethod
    def _to_openai_messages(messages: List[dict]) -> list[dict]:
        out = []
        for m in messages:
            entry = {"role": m["role"], "content": m.get("content") or ""}
            if m["role"] == "tool":
                entry["tool_call_id"] = m.get("tool_call_id")
                entry["name"] = m.get("name")
            out.append(entry)
        return out


class AnthropicAdapter(BaseChatAdapter):
    """Anthropic /v1/messages formatına çevirir."""

    def send(self, messages, model, tools_schema=None, temperature=0.7) -> AdapterResponse:
        url = f"{self.provider.base_url.rstrip('/')}/messages"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.provider.api_key,
            "anthropic-version": self.provider.extra_headers.get(
                "anthropic-version", "2023-06-01"
            ),
        }

        system_prompt = ""
        converted: list[dict] = []
        for m in messages:
            if m["role"] == "system":
                system_prompt += (m.get("content") or "") + "\n"
            elif m["role"] == "tool":
                converted.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": m.get("tool_call_id"),
                                "content": m.get("content") or "",
                            }
                        ],
                    }
                )
            else:
                converted.append({"role": m["role"], "content": m.get("content") or ""})

        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": 2000,
            "messages": converted,
            "temperature": temperature,
        }
        if system_prompt.strip():
            payload["system"] = system_prompt.strip()
        if tools_schema:
            payload["tools"] = tools_schema

        data = _post_json(url, headers, payload)
        content_text = ""
        tool_calls = []
        for block in data.get("content", []):
            if block.get("type") == "text":
                content_text += block.get("text", "")
            elif block.get("type") == "tool_use":
                tool_calls.append(
                    ToolCall(id=block["id"], name=block["name"], arguments=block.get("input", {}))
                )
        return AdapterResponse(content=content_text, tool_calls=tool_calls, raw=data)


class OllamaAdapter(BaseChatAdapter):
    """Yerel Ollama /api/chat formatına çevirir (basit; araç desteği modele bağlı)."""

    def send(self, messages, model, tools_schema=None, temperature=0.7) -> AdapterResponse:
        url = f"{self.provider.base_url.rstrip('/')}/api/chat"
        headers = {"Content-Type": "application/json"}
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": m["role"], "content": m.get("content") or ""}
                for m in messages
                if m["role"] != "tool"
            ],
            "stream": False,
            "options": {"temperature": temperature},
        }
        if tools_schema:
            payload["tools"] = tools_schema

        data = _post_json(url, headers, payload)
        msg = data.get("message", {})
        content = msg.get("content", "")
        tool_calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            tool_calls.append(
                ToolCall(id=fn.get("name", "call"), name=fn.get("name"), arguments=fn.get("arguments", {}))
            )
        return AdapterResponse(content=content, tool_calls=tool_calls, raw=data)


def build_adapter(provider: ProviderConfig) -> BaseChatAdapter:
    """Provider tipine göre doğru adaptörü döndürür (basit factory)."""
    if provider.type in (ProviderType.OPENAI_COMPATIBLE, ProviderType.LM_STUDIO):
        return OpenAICompatibleAdapter(provider)
    if provider.type == ProviderType.ANTHROPIC:
        return AnthropicAdapter(provider)
    if provider.type == ProviderType.OLLAMA:
        return OllamaAdapter(provider)
    raise ValueError(f"Bilinmeyen sağlayıcı tipi: {provider.type}")
