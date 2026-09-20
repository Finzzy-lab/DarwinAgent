# Darwin

Modüler, sağlayıcıdan bağımsız bir AI Agent mimarisi. Çekirdek mantık (Core
Engine) ile kullanıcı arayüzleri (CLI / GUI) kesin çizgilerle ayrılmıştır;
model listeleri asla sabit kodlanmaz, her zaman ilgili sağlayıcının API'sinden
anlık olarak çekilir.

## Klasör Yapısı

```
darwin/
├── core/                    # UI'dan tamamen bağımsız çekirdek
│   ├── engine.py            # CoreEngine - tek giriş noktası
│   ├── adapters.py          # Sağlayıcıya özel istek/yanıt çevirimi
│   ├── model_fetcher.py     # Dinamik model çekici (sabit liste YOK)
│   ├── providers.py         # ProviderConfig / ProviderType tanımları
│   ├── tools.py             # Genişletilebilir araç (tool) sistemi
│   └── config.py            # Sağlayıcı ayarlarının diske kaydı
├── interfaces/
│   ├── cli.py                # Terminal arayüzü
│   └── gui.py                 # Jarvis tarzı masaüstü arayüzü (CustomTkinter)
├── main_cli.py
├── main_gui.py
└── requirements.txt
```

## Mimari İlkeler

1. **Core / UI ayrımı**: `core/` paketi hiçbir yerde `print()`, `input()`
   veya bir UI kütüphanesi import etmez. Dışarıya tek temiz arabirim sunar:
   `CoreEngine.chat(text) -> Iterator[EngineEvent]`. CLI ve GUI bu jeneratörü
   tüketir; nasıl gösterileceğine kendileri karar verir.

2. **Dinamik model keşfi**: `ModelFetcher`, `ProviderConfig.type`'a göre
   doğru uç noktaya (`/v1/models`, Anthropic `/v1/models`, Ollama
   `/api/tags`, LM Studio `/v1/models`) gerçek bir HTTP isteği atar ve
   yalnızca o anda erişilebilir/yetkilendirilmiş modelleri döndürür. Kod
   içinde hiçbir model adı hardcoded değildir.

3. **Sağlayıcı-agnostik sohbet**: `core/adapters.py`, birleşik mesaj
   formatını her sağlayıcının kendi JSON şemasına çevirir (OpenAI-uyumlu,
   Anthropic, Ollama). Yeni bir sağlayıcı eklemek için sadece
   `providers.py`'ye bir şablon ve gerekiyorsa `adapters.py`'ye küçük bir
   adaptör eklemek yeterlidir; `engine.py` değişmez.

4. **Araç sistemi**: `ToolRegistry` ile yeni araçlar tek bir dekoratörle
   eklenir; Core, LLM'in döndürdüğü `tool_calls`'ı otomatik çalıştırıp
   sonucu tekrar modele geçiren bir ReAct döngüsü işletir.

## Kurulum

```bash
python -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Core motor yalnızca Python standart kütüphanesini kullanır; `customtkinter`
sadece GUI için gereklidir. Sadece CLI kullanacaksanız kurmanıza gerek yok.

## Kullanım

### CLI

```bash
python main_cli.py
```

Sizden bir sağlayıcı (OpenAI, Anthropic, Groq, Ollama, LM Studio veya özel
bir OpenAI-uyumlu adres) ve ardından o sağlayıcıdan **canlı çekilen** model
listesinden bir model seçmenizi ister.

### GUI ("Jarvis" modu)

```bash
python main_gui.py
```

Koyu temalı, tek vurgu renkli (cyan) bir arayüz açılır. Üstteki iki açılır
menüden sağlayıcı ve model seçilir; durum noktası bağlantı durumuna göre
renk değiştirir (sarı = bağlanıyor, yeşil = hazır, kırmızı = hata, parlak
cyan = yanıt üretiliyor). Tüm ağ çağrıları arka plan thread'lerinde
çalışır, arayüz asla kilitlenmez.

## Yeni Bir Sağlayıcı Eklemek

`core/providers.py` içindeki `KNOWN_PROVIDER_TEMPLATES` sözlüğüne yeni bir
`ProviderConfig` eklemek çoğu zaman yeterlidir (sağlayıcı OpenAI-uyumlu
`/v1/models` + `/v1/chat/completions` sunuyorsa). Farklı bir API şekli
kullanıyorsa:

1. `ProviderType` enum'una yeni bir değer ekleyin.
2. `model_fetcher.py`'de o tip için bir `_fetch_...` metodu yazın.
3. `adapters.py`'de o tip için bir `BaseChatAdapter` alt sınıfı yazın ve
   `build_adapter()` fabrikasına ekleyin.

`engine.py` ve arayüzlerde **hiçbir değişiklik gerekmez**.

## Yeni Bir Araç Eklemek

```python
from core import build_default_registry

registry = build_default_registry()

@registry.register(
    "web_search_stub",
    "Verilen sorguyu arar (örnek).",
    {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
)
def web_search_stub(query: str) -> str:
    return f"'{query}' için örnek sonuç."
```

Bu registry'yi `CoreEngine(..., tools=registry)` olarak geçirmeniz yeterli.

## Güvenlik Notu

`core/config.py`, API anahtarlarını `~/.darwin/providers.json` içine düz
metin olarak kaydeder (yalnızca yerel geliştirme kolaylığı içindir).
Üretim kullanımında bir işletim sistemi anahtar zinciri (keyring) veya
ortam değişkenleri ile değiştirilmesi önerilir.
