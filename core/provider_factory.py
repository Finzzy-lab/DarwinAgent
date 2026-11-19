"""Construct the configured model provider."""

from __future__ import annotations

from .config import Settings
from .gemini import GeminiClient
from .openai_compatible import OpenAICompatibleProvider
from .provider import Provider
from .rate_limiter import RateLimiter


def create_provider(settings: Settings) -> Provider:
    limiter = RateLimiter(settings.min_request_interval)
    if settings.provider == "gemini":
        return GeminiClient(settings.api_key, settings.request_timeout, settings.retry_attempts, limiter)
    if settings.provider == "openai-compatible":
        if not settings.provider_base_url:
            raise RuntimeError("DARWIN_PROVIDER_BASE_URL gerekli (ör. http://localhost:11434/v1).")
        return OpenAICompatibleProvider(settings.provider_base_url, settings.api_key, settings.request_timeout, settings.retry_attempts, limiter)
    raise RuntimeError(f"Desteklenmeyen sağlayıcı: {settings.provider}")
