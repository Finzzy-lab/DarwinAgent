"""
Darwin :: core.providers
-------------------------
Sağlayıcı (provider) tanımları için hafif veri modelleri.

Bir "ProviderConfig", Darwin'in bir LLM sağlayıcısına nasıl bağlanacağını
tarif eder: hangi tipte bir API'ye konuştuğu (OpenAI-uyumlu / Anthropic /
Ollama / LM Studio), taban URL'i, ve varsa API anahtarı.

Burada KASITLI olarak hiçbir sabit model adı / model listesi YOKTUR.
Modeller her zaman ModelFetcher tarafından çalışma anında (runtime) çekilir.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class ProviderType(str, Enum):
    """Darwin'in bildiği API "lehçeleri". Yeni bir sağlayıcı eklemek için
    çoğu zaman yeni bir Enum değeri bile gerekmez; OPENAI_COMPATIBLE
    lehçesi OpenAI, Groq, Mistral, DeepSeek, Together, OpenRouter, xAI,
    LM Studio gibi /v1/models + /v1/chat/completions sunan her sağlayıcıyı
    kapsar.
    """

    OPENAI_COMPATIBLE = "openai_compatible"   # /v1/models, /v1/chat/completions
    ANTHROPIC = "anthropic"                   # /v1/models, /v1/messages
    OLLAMA = "ollama"                         # /api/tags, /api/chat
    LM_STUDIO = "lm_studio"                   # OpenAI-uyumlu, genelde authsız


@dataclass
class ProviderConfig:
    """Tek bir sağlayıcı bağlantısını tanımlar.

    name        : Kullanıcıya gösterilecek kısa isim ("OpenAI", "Ev Ollama'sı" ...)
    type        : ProviderType - hangi API lehçesi kullanılacak
    base_url    : API kök adresi (sondaki / olmadan)
    api_key     : Varsa gizli anahtar. Yerel sağlayıcılarda None olabilir.
    requires_key: UI'nin anahtar alanı göstermesi gerekip gerekmediği
    extra_headers: Bazı sağlayıcılar (ör. Anthropic) ekstra header ister
    """

    name: str
    type: ProviderType
    base_url: str
    api_key: Optional[str] = None
    requires_key: bool = True
    extra_headers: dict = field(default_factory=dict)

    def is_ready(self) -> bool:
        """Bu sağlayıcı ile şu an istek atılabilir mi?"""
        if self.requires_key and not self.api_key:
            return False
        return bool(self.base_url)


# Kullanıcının kolayca başlayabilmesi için hazır BAĞLANTI şablonları.
# DİKKAT: Bunlar model listesi DEĞİL, sadece "bu adrese böyle bağlan" bilgisi.
# Model isimleri burada YOKTUR; her zaman ModelFetcher ile çekilir.
KNOWN_PROVIDER_TEMPLATES: dict[str, ProviderConfig] = {
    "openai": ProviderConfig(
        name="OpenAI",
        type=ProviderType.OPENAI_COMPATIBLE,
        base_url="https://api.openai.com/v1",
        requires_key=True,
    ),
    "anthropic": ProviderConfig(
        name="Anthropic",
        type=ProviderType.ANTHROPIC,
        base_url="https://api.anthropic.com/v1",
        requires_key=True,
        extra_headers={"anthropic-version": "2023-06-01"},
    ),
    "groq": ProviderConfig(
        name="Groq",
        type=ProviderType.OPENAI_COMPATIBLE,
        base_url="https://api.groq.com/openai/v1",
        requires_key=True,
    ),
    "mistral": ProviderConfig(
        name="Mistral",
        type=ProviderType.OPENAI_COMPATIBLE,
        base_url="https://api.mistral.ai/v1",
        requires_key=True,
    ),
    "deepseek": ProviderConfig(
        name="DeepSeek",
        type=ProviderType.OPENAI_COMPATIBLE,
        base_url="https://api.deepseek.com/v1",
        requires_key=True,
    ),
    "openrouter": ProviderConfig(
        name="OpenRouter",
        type=ProviderType.OPENAI_COMPATIBLE,
        base_url="https://openrouter.ai/api/v1",
        requires_key=True,
    ),
    "ollama": ProviderConfig(
        name="Ollama (Yerel)",
        type=ProviderType.OLLAMA,
        base_url="http://localhost:11434",
        requires_key=False,
    ),
    "lm_studio": ProviderConfig(
        name="LM Studio (Yerel)",
        type=ProviderType.LM_STUDIO,
        base_url="http://localhost:1234/v1",
        requires_key=False,
    ),
}
