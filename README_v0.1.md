# Darwin v0.5.13

> Bu dosya tarihsel v0.1 notlarını saklar. Güncel kurulum ve sürüm bilgisi için
> [README.md](README.md) dosyasına bakın.

## Kurulum

```bash
cd Darwin
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .
cp .env.example .env
```

`.env` içine yalnızca Gemini API anahtarını yazın. Anahtar kaynak koda eklenmez.
Geçici ağ, kota ve sunucu hataları için sağlayıcı çağrıları varsayılan olarak iki
kez yeniden denenir; bunu `DARWIN_RETRY_ATTEMPTS` ile değiştirebilirsiniz.
`DARWIN_GEMINI_GROUNDING=1` genel grounding'i etkinleştirir. Araştırma veya
güncel bilgi isteği algılandığında grounding ayrıca otomatik açılır; kodlama ve
normal sohbet istekleri internete çıkmaz.
Grounding desteklemeyen yerel/OpenAI uyumlu sağlayıcılarda Darwin bunu modele
açıkça bildirir ve güncel web verisi varmış gibi davranmaz.
Gemini grounding kaynakları yanıta en fazla beş benzersiz `http/https` bağlantısı
olarak eklenir; diğer URI şemaları reddedilir.

Gemini yerine OpenAI uyumlu bir sağlayıcı veya yerel Ollama kullanmak için:

```env
DARWIN_PROVIDER=openai-compatible
DARWIN_PROVIDER_BASE_URL=http://localhost:11434/v1
DARWIN_PROVIDER_API_KEY=
```

OpenRouter gibi anahtar isteyen bir endpoint için `DARWIN_PROVIDER_API_KEY`
alanını doldurun.

Tek model varsayılan davranıştır. İleride görev türüne göre farklı modeller
kullanmak için seçilen sağlayıcıdaki model kimliklerini şu isteğe bağlı alanlara
ekleyebilirsiniz: `DARWIN_MODEL_ROUTE_CODING`, `DARWIN_MODEL_ROUTE_RESEARCH`,
`DARWIN_MODEL_ROUTE_FILE_ANALYSIS`, `DARWIN_MODEL_ROUTE_GENERAL` ve
`DARWIN_MODEL_ROUTE_DEFAULT`. Route alanları yoksa `.env` içindeki seçili model
kullanılır. Route modeli hata verirse aynı turda varsayılan seçili modele bir
kez geri dönülür.

## Çalıştırma

```bash
darwin
```

Tek seferlik görev için:

```bash
darwin "testleri çalıştır ve hataları düzelt"
```

Karar mekanizmasını LLM çağırmadan incelemek için:

```bash
darwin --analyze "testleri çalıştır ve dosyayı düzelt"
```

Yerel kurulumu API çağrısı yapmadan denetlemek için:

```bash
darwin --doctor
```

Bu mod JSON olarak görev türünü, karmaşıklığı, riski, seçilen araçları,
network/sandbox gereksinimini ve hafıza kategorilerini gösterir.

Başka bir proje klasöründe başlatmak için:

```bash
darwin --workspace /path/to/project
```

Sandboxı yalnızca tek çalıştırma için kapatmak gerekirse `--no-sandbox`
kullanılabilir; varsayılan güvenli ayardır.

Tamamen salt-okuma bir oturum için `darwin --read-only` kullanılabilir. Bu modda
dosya yazma, terminal ve browser araçları kullanıcı onayı olsa bile reddedilir.
Kalıcı ayar için `DARWIN_PERMISSION_MODE=read-only` kullanılabilir.

Oturum içinde `:status` çalışma alanı, model, skill, hafıza ve sandbox
durumunu; `:model` güncel katalogdan model değişimini; `:clear` yeni section
başlatmayı; `:decision <istek>` LLM çağırmadan karar katmanını incelemeyi;
`:reload` yerel skill ve public-apis indekslerini sohbeti sıfırlamadan yenilemeyi;
`:memory <sorgu>` yerel hafıza aramasını LLM çağırmadan görmeyi;
`:tools` etkin araç listesini görmeyi;
`:skills` indekslenmiş dış skill metadata listesini görmeyi;
`:plan` aktif görevin adımlarını ve durumlarını görmeyi;
`:feedback iyi|kötü [not]` açık kullanıcı geri bildirimini yerel
strateji hafızasına kaydetmeyi; `:help` kullanılabilir CLI komutlarını gösterir.
Eşleşen strateji geri bildirimleri sonraki karar analizine modelsiz sinyal
olarak alınır; olumsuz sinyal planlama modunu temkinli hale getirir, olumlu
sinyal confidence değerine küçük ve sınırlı bir katkı yapar. Bu sinyaller
hiçbir zaman güvenlik izinlerini gevşetmez.

İsterseniz doğrudan proje kökündeki giriş dosyasını da çalıştırabilirsiniz:

```bash
python main.py
```

`main.py` ilk çalıştırmada proje içindeki `.venv` ortamını oluşturur ve eksik
olan `rich` ile `prompt_toolkit` paketlerini kurar. Paketler zaten kuruluysa
indirme yapılmaz. Böylece sonraki açılışlarda yalnızca kısa bir import kontrolü
ve uygulama başlangıcı gerçekleşir.

CLI yalnızca sunum ve kullanıcı onayı katmanıdır. Provider, agent loop, araçlar,
skill dizini, katalog ve yerel hafıza [core/runtime.py](/home/finzzy/Projeler/Darwin/core/runtime.py)
içindeki `DarwinRuntime` tarafından oluşturulur. Arayüzler görevleri
`run_task()` ve kararları `analyze_task()` üzerinden kullanır; ilerideki GUI
ayrı bir hedef değildir; CLI tek kullanıcı arayüzüdür.

Darwin başlarken Gemini API'den güncel `generateContent` modellerini alır ve
kullanıcıya yalnızca metin üreten LLM modellerini gösterir. İlk model seçimi
ok tuşları ve Enter ile yapılır, seçim `.env` içindeki `DARWIN_MODEL` alanına
kaydedilir. Sonraki açılışlarda kayıtlı model katalog çağrısı yapılmadan
doğrudan kullanılır. Sağlayıcı değiştiğinde model kayıtları birbirine
karışmaması için sağlayıcı bazlı `.env` alanlarında tutulur.
Model seçiminden sonra CLI; model, sağlayıcı, workspace, izin modu, sandbox,
araçlar, skill kaynakları ve yerel hafıza sayısını kompakt bir başlangıç
panelinde gösterir.
Dosya yazma ve terminal komutları aynı CLI oturumunda araç türü
başına bir kez onay ister; yeni oturumda izinler sıfırlanır. Hafıza
aktif çalışma alanının `.darwin/memory/` klasöründe yerel JSONL olarak tutulur;
konuşmalar, kararlar, projeler, kullanıcı ve
stratejiler ayrı kategorilerdedir. Geri çağırma deterministik anahtar kelime
eşleşmesiyle yapılır ve hiçbir model hafıza kaydı seçmez.
Ham konuşmalar L0, modelsiz atom kayıtları L1, proje/karar kayıtları L2,
kullanıcı ve kalıcı strateji kayıtları L3 olarak işaretlenir; geri çağırmada
üst katmanlar önce değerlendirilir.
Karar kayıtları ayrıca nedenleri, confidence değeri, kullanılan model ve model
route’u, skill profili ve seçilen skill/API adaylarını içerir; bu günlük karar
mekanizmasını değerlendirmek için kullanılır.
Agent, kullanıcı mesajlarındaki açık tercih, proje ve strateji sinyallerini de
LLM kullanmadan ilgili hafıza kategorisine ayırır; anahtar ve token benzeri
değerler kaydedilmeden önce maskelenir.
Konuşma geçmişi de aynı maskeleme katmanından geçer.
Hafıza kökü ve kategori klasörleri Unix sistemlerinde `0700`, JSONL hafıza
dosyaları `0600` izinleriyle oluşturulur.
Proje inceleme isteklerinde agent önce salt-okuma `list_files` aracıyla yapıyı
keşfeder; hassas dosyalar listelenmez.
Dosya içinde arama isteklerinde shell komutu çalıştırmadan salt-okuma
`search_files` aracı kullanılır; sonuç sayısı ve satır uzunluğu sınırlıdır.
Her görev için deterministik bir adım planı `.darwin/task_plan.json` içinde
atomic olarak tutulur; CLI içinden `:plan` ile izlenebilir.
Kod değişikliklerinde `edit_file` exact-match kontrolü kullanılır; eşleşme yoksa
veya birden fazlaysa dosya değiştirilmez.
Dosya yazma ve düzenleme araçları tek dosyada 1 MB sınırı uygular.
Karar nesnesi ayrıca ağ erişimi, sandbox gereksinimi ve bağlama alınacak hafıza
kategorilerini belirler.
Agent oturum bağlamı da `DARWIN_MAX_HISTORY_MESSAGES` ile sınırlıdır; eski
tamamlanmış turlar deterministik olarak budanır, araç çağrısı çiftleri bölünmez.
Agent aynı araç ve aynı argümanlarla art arda takılırsa üçüncü tekrar güvenlik
nedeniyle durdurulur; döngü sonucu yerel konuşma kaydına yazılır.
Araç katmanı `.env`, `.git`, özel anahtar ve bilinen kimlik bilgisi dosyalarını
okuma veya yazmadan önce engeller. Terminal alt süreci de API anahtarı, token,
secret ve parola ortam değişkenlerini miras almaz; `.darwin` iç kayıtları da
araçlardan gizlidir. Dosya ve terminal çıktılarındaki credential benzeri
değerler modele gönderilmeden önce maskelenir. `DARWIN_TERMINAL_SANDBOX=1`
ile `bwrap` varsa terminal yalnızca `/workspace` bağlamında çalışır; `bwrap`
yoksa komut güvenlik nedeniyle çalıştırılmaz. Ağ izolasyonu sistem kullanıcı
alanı izinlerine bağlıdır ve ayrıca doğrulanmalıdır.
`cd /`, `cd ~`, `../` ve çalışma alanı dışındaki mutlak okuma yolları da
politika tarafından reddedilir.
Terminalden doğrudan ağ erişimi (`curl`, `wget`, `ssh`, uzak git işlemleri,
paket indirme ve Python/Node/Ruby/Perl ağ modülleri) de reddedilir; ağ erişimi
LLM sağlayıcısı veya açıkça etkinleştirilen browser-use aracıyla sınırlıdır.

İleri güvenlik katmanı için `SectionAuthorizer` HMAC tabanlı, süreli ve araç
kapsamına bağlı section biletleri üretir. Bu API v0.1'de varsayılan izin akışını
değiştirmez. `DARWIN_AUTH_SECRET` tanımlanırsa CLI başlangıçta parolayı gizli
olarak ister ve geçerli section biletini yalnızca `write_file` ile
`run_terminal` kapsamlarında etkinleştirir.

Browser-use entegrasyonu isteğe bağlı ve varsayılan olarak kapalıdır. Açmak
için `DARWIN_BROWSER_USE=1` ile birlikte açık bir
`DARWIN_BROWSER_ALLOWED_DOMAINS=docs.python.org,github.com` allowlist'i gerekir.
`browser_task` her çağrıda kullanıcı onayına tabidir; browser-use kurulmamışsa
Darwin bunu çalışma zamanında açık bir hata olarak bildirir. Kurulum için:

```bash
pip install -e ".[browser]"
```
