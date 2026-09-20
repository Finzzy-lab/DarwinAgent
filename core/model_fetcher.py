"""
Darwin :: core.model_fetcher
------------------------------
Dinamik Model Sağlayıcı / Model Çekme Sistemi.

Bu modülde KESİNLİKLE sabit (hardcoded) bir model adı listesi YOKTUR.
Her ProviderType için, ilgili sağlayıcının kendi "modelleri listele"
uç noktasına gerçek bir HTTP isteği atılır ve dönen, o anda erişilebilir
ve yetkilendirilmiş modeller kullanıcıya sunulur.

Desteklenen keşif uç noktaları:
  - OpenAI-uyumlu bulut sağlayıcılar -> GET {base_url}/models   (Bearer key)
  - Anthropic                        -> GET {base_url}/models   (x-api-key)
  - Ollama (yerel)                   -> GET {base_url}/api/tags
  - LM Studio (yerel)                -> GET {base_url}/v1/models (genelde authsız)

Bir sağlayıcı geçici olarak erişilemezse (yanlış anahtar, sunucu kapalı,
ağ hatası) ModelFetcher boş liste + açıklayıcı bir ModelFetchError döndürür;
UI katmanı bunu kullanıcıya gösterir. Program asla sahte/uydurma bir model
adı üretip listelemez.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import List

from .providers import ProviderConfig, ProviderType


class ModelFetchError(RuntimeError):
    """Model listesi çekilirken oluşan hataları taşır (UI dostu mesajla)."""


@dataclass
class ModelInfo:
    """Sağlayıcıdan dönen tek bir modelin normalize edilmiş temsili."""

    id: str                 # API çağrılarında kullanılacak gerçek model adı
    display_name: str       # UI'de gösterilecek isim (çoğu zaman id ile aynı)
    owned_by: str = ""      # Sağlayıcının bildirdiği sahip/organizasyon bilgisi
    raw: dict | None = None  # Sağlayıcıdan gelen ham JSON (ileri seviye kullanım için)


def _http_get_json(url: str, headers: dict, timeout: float = 15.0) -> dict:
    """Küçük, bağımlılıksız bir HTTP GET + JSON parse yardımcı fonksiyonu.

    Ek bağımlılık (requests) zorunlu kılmamak için stdlib urllib kullanılır;
    proje isterse core dışındaki katmanlarda `requests` de kullanabilir.
    """
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace") if e.fp else ""
        raise ModelFetchError(
            f"HTTP {e.code} hatası: {url} -> {detail[:300]}"
        ) from e
    except urllib.error.URLError as e:
        raise ModelFetchError(f"Bağlantı kurulamadı: {url} -> {e.reason}") from e
    except json.JSONDecodeError as e:
        raise ModelFetchError(f"Sağlayıcı geçersiz JSON döndürdü: {url}") from e


class ModelFetcher:
    """Bir ProviderConfig alır, o sağlayıcının o anda gerçekten erişilebilir
    ve yetkilendirilmiş modellerini dinamik olarak döndürür.
    """

    def fetch(self, provider: ProviderConfig) -> List[ModelInfo]:
        if not provider.is_ready():
            raise ModelFetchError(
                f"'{provider.name}' hazır değil: API anahtarı veya adres eksik."
            )

        if provider.type == ProviderType.OPENAI_COMPATIBLE:
            return self._fetch_openai_compatible(provider)
        if provider.type == ProviderType.ANTHROPIC:
            return self._fetch_anthropic(provider)
        if provider.type == ProviderType.OLLAMA:
            return self._fetch_ollama(provider)
        if provider.type == ProviderType.LM_STUDIO:
            return self._fetch_lm_studio(provider)

        raise ModelFetchError(f"Bilinmeyen sağlayıcı tipi: {provider.type}")

    # ------------------------------------------------------------------
    # Bulut / OpenAI-uyumlu sağlayıcılar (OpenAI, Groq, Mistral, DeepSeek,
    # OpenRouter, ve /v1/models sunan diğer herhangi bir uyumlu sağlayıcı)
    # ------------------------------------------------------------------
    def _fetch_openai_compatible(self, provider: ProviderConfig) -> List[ModelInfo]:
        url = f"{provider.base_url.rstrip('/')}/models"
        headers = {"Authorization": f"Bearer {provider.api_key}"}
        headers.update(provider.extra_headers)
        data = _http_get_json(url, headers)

        items = data.get("data", data if isinstance(data, list) else [])
        models = []
        for item in items:
            model_id = item.get("id") or item.get("name")
            if not model_id:
                continue
            models.append(
                ModelInfo(
                    id=model_id,
                    display_name=model_id,
                    owned_by=item.get("owned_by", ""),
                    raw=item,
                )
            )
        return sorted(models, key=lambda m: m.display_name)

    # ------------------------------------------------------------------
    # Anthropic - kendi /v1/models uç noktasını sunar
    # ------------------------------------------------------------------
    def _fetch_anthropic(self, provider: ProviderConfig) -> List[ModelInfo]:
        url = f"{provider.base_url.rstrip('/')}/models"
        headers = {
            "x-api-key": provider.api_key,
            "anthropic-version": provider.extra_headers.get(
                "anthropic-version", "2023-06-01"
            ),
        }
        data = _http_get_json(url, headers)
        items = data.get("data", [])
        models = []
        for item in items:
            model_id = item.get("id")
            if not model_id:
                continue
            models.append(
                ModelInfo(
                    id=model_id,
                    display_name=item.get("display_name", model_id),
                    owned_by="anthropic",
                    raw=item,
                )
            )
        return sorted(models, key=lambda m: m.display_name, reverse=True)

    # ------------------------------------------------------------------
    # Ollama (yerel) - /api/tags, o anda diskte indirilmiş modelleri döner
    # ------------------------------------------------------------------
    def _fetch_ollama(self, provider: ProviderConfig) -> List[ModelInfo]:
        url = f"{provider.base_url.rstrip('/')}/api/tags"
        data = _http_get_json(url, headers={})
        items = data.get("models", [])
        models = []
        for item in items:
            name = item.get("name") or item.get("model")
            if not name:
                continue
            models.append(
                ModelInfo(
                    id=name,
                    display_name=name,
                    owned_by="ollama-local",
                    raw=item,
                )
            )
        return sorted(models, key=lambda m: m.display_name)

    # ------------------------------------------------------------------
    # LM Studio (yerel) - OpenAI uyumlu /v1/models, genelde authsız
    # ------------------------------------------------------------------
    def _fetch_lm_studio(self, provider: ProviderConfig) -> List[ModelInfo]:
        url = f"{provider.base_url.rstrip('/')}/models"
        headers = {}
        if provider.api_key:
            headers["Authorization"] = f"Bearer {provider.api_key}"
        data = _http_get_json(url, headers)
        items = data.get("data", [])
        models = []
        for item in items:
            model_id = item.get("id")
            if not model_id:
                continue
            models.append(
                ModelInfo(id=model_id, display_name=model_id, owned_by="lm-studio", raw=item)
            )
        return sorted(models, key=lambda m: m.display_name)
