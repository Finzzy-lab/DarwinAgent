"""
Darwin :: core.config
------------------------
Kullanıcının eklediği sağlayıcı bağlantılarını (isim, tip, base_url, api_key)
basit bir JSON dosyasında saklar/okur. Şifreleme yapmaz; sadece yerel
kullanım içindir. Üretimde gerçek bir secret store (keyring, env var vb.)
önerilir - `save_providers` fonksiyonunu değiştirmeden bu katmanı sarmalamak
yeterlidir.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List

from .providers import ProviderConfig, ProviderType

CONFIG_DIR = Path(os.environ.get("DARWIN_HOME", Path.home() / ".darwin"))
CONFIG_FILE = CONFIG_DIR / "providers.json"


def load_providers() -> List[ProviderConfig]:
    if not CONFIG_FILE.exists():
        return []
    try:
        raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []

    providers = []
    for item in raw:
        try:
            providers.append(
                ProviderConfig(
                    name=item["name"],
                    type=ProviderType(item["type"]),
                    base_url=item["base_url"],
                    api_key=item.get("api_key"),
                    requires_key=item.get("requires_key", True),
                    extra_headers=item.get("extra_headers", {}),
                )
            )
        except (KeyError, ValueError):
            continue
    return providers


def save_providers(providers: List[ProviderConfig]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = [
        {
            "name": p.name,
            "type": p.type.value,
            "base_url": p.base_url,
            "api_key": p.api_key,
            "requires_key": p.requires_key,
            "extra_headers": p.extra_headers,
        }
        for p in providers
    ]
    CONFIG_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def add_or_update_provider(provider: ProviderConfig) -> None:
    providers = load_providers()
    providers = [p for p in providers if p.name != provider.name]
    providers.append(provider)
    save_providers(providers)
