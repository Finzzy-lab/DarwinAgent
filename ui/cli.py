"""
Darwin :: interfaces.cli
---------------------------
Core Engine'e bağlanan minimal terminal arayüzü.

Bu dosya CoreEngine'in nasıl çalıştığını BİLMEZ; sadece onun sunduğu
temiz arabirimi (ProviderConfig, ModelFetcher, CoreEngine, EngineEvent)
kullanır. Bu, "UI katmanını Core'dan kesin ayır" gereksiniminin CLI
tarafındaki kanıtıdır.
"""

from __future__ import annotations

import sys
from pathlib import Path

# core/ paketine erişim için proje kökünü path'e ekle (script doğrudan
# çalıştırıldığında da import edilebilsin diye)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import (  # noqa: E402
    CoreEngine,
    KNOWN_PROVIDER_TEMPLATES,
    ModelFetcher,
    ModelFetchError,
    ProviderConfig,
    ProviderType,
    build_default_registry,
    config,
)


def _pick(prompt: str, options: list[str]) -> int:
    for i, opt in enumerate(options, 1):
        print(f"  [{i}] {opt}")
    while True:
        raw = input(prompt).strip()
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return int(raw) - 1
        print("Geçersiz seçim, tekrar deneyin.")


def select_provider() -> ProviderConfig:
    saved = config.load_providers()
    templates = list(KNOWN_PROVIDER_TEMPLATES.items())

    print("\n=== Darwin :: Sağlayıcı Seç ===")
    labels = [f"{p.name} (kayıtlı)" for p in saved] + [
        f"{cfg.name} (yeni bağlantı)" for _, cfg in templates
    ] + ["Özel / OpenAI-uyumlu adres gir"]

    idx = _pick("Seçiminiz: ", labels)

    if idx < len(saved):
        return saved[idx]

    idx -= len(saved)
    if idx < len(templates):
        key, base_cfg = templates[idx]
        provider = ProviderConfig(
            name=base_cfg.name,
            type=base_cfg.type,
            base_url=base_cfg.base_url,
            requires_key=base_cfg.requires_key,
            extra_headers=dict(base_cfg.extra_headers),
        )
        if provider.requires_key:
            provider.api_key = input(f"{provider.name} için API anahtarı: ").strip()
        config.add_or_update_provider(provider)
        return provider

    # Özel sağlayıcı
    name = input("Sağlayıcı adı: ").strip() or "Özel Sağlayıcı"
    base_url = input("Base URL (ör. https://.../v1): ").strip()
    api_key = input("API anahtarı (yoksa boş bırak): ").strip() or None
    provider = ProviderConfig(
        name=name,
        type=ProviderType.OPENAI_COMPATIBLE,
        base_url=base_url,
        api_key=api_key,
        requires_key=bool(api_key),
    )
    config.add_or_update_provider(provider)
    return provider


def select_model(provider: ProviderConfig) -> str:
    fetcher = ModelFetcher()
    print(f"\n'{provider.name}' için modeller çekiliyor...")
    try:
        models = fetcher.fetch(provider)
    except ModelFetchError as exc:
        print(f"HATA: {exc}")
        sys.exit(1)

    if not models:
        print("Bu sağlayıcıda hiç erişilebilir model bulunamadı.")
        sys.exit(1)

    idx = _pick("Model seçin: ", [m.display_name for m in models])
    return models[idx].id


def run() -> None:
    provider = select_provider()
    model = select_model(provider)

    engine = CoreEngine(provider=provider, model=model, tools=build_default_registry())

    print(f"\nDarwin hazır. ({provider.name} / {model})")
    print("Çıkmak için 'exit' yazın, geçmişi temizlemek için 'reset' yazın.\n")

    while True:
        try:
            user_input = input("Sen> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGörüşürüz.")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Görüşürüz.")
            break
        if user_input.lower() == "reset":
            engine.reset()
            print("(geçmiş temizlendi)")
            continue

        for event in engine.chat(user_input):
            if event.type == "assistant_message":
                print(f"Darwin> {event.text}")
            elif event.type == "tool_call":
                print(f"  [araç çağrısı] {event.tool_name}({event.payload})")
            elif event.type == "tool_result":
                print(f"  [araç sonucu] {event.tool_name} -> {event.text}")
            elif event.type == "error":
                print(f"  [HATA] {event.text}")


if __name__ == "__main__":
    run()
