# Darwin Proje Bağlamı

## Sürüm

Mevcut sürüm: **0.5.13**. Kurulum sihirbazı tamamlanana kadar sürüm 0.5.x
aralığında tutulacak; bundan sonraki anlamlı kod güncellemelerinde patch sürümü
artırılacak. Darwin’ın kullanıcı arayüzü CLI’dır; ayrı GUI geliştirilmeyecek.

## Amaç

Darwin, kodlama ağırlıklı ve kişisel asistan olarak kullanılabilen bir agent’tır.
Kullanıcı doğal dille görev verir; Darwin karar verir, gerekli bağlamı seçer,
araçları çağırır, sonuçları kontrol eder ve agent loop içinde görevi tamamlamaya
çalışır. İlk hedef Linux ve aktif proje klasörüdür. Tüm bilgisayara erişim daha
sonraki, ayrı izin ve sandbox çalışmasıdır.

## Kullanıcı kararları

- İlk sağlayıcı Gemini’dir; API anahtarları yalnızca `.env` dosyasındadır.
- Model listesi sağlayıcı API’sinden dinamik alınır ve sadece metin üreten LLM’ler gösterilir.
- Seçilen model `.env` içine kaydedilir; kayıtlı model varsa katalog tekrar sorulmaz.
- Mimari çoklu sağlayıcı ve lokal model kullanımına açıktır.
- CLI, Rich ve ok tuşu destekli seçim kullanır; core ile CLI ayrıdır.
- Dosya okuma/yazma, dosya arama, terminal ve ileride web/browser araçları vardır.
- Hafıza tamamen yereldir ve projects, user, conversations, decisions, strategies, system bölümlerindedir.
- Hafıza organizasyonu ve karar katmanı başlangıçta LLM tarafından yapılmaz.
- İzinler section başına çalışır; isteğe bağlı HMAC tabanlı section bileti vardır.
- Prompt injection’e karşı araç, skill, hafıza ve katalog metinleri güvenilmeyen veri kabul edilir.
- İlk aşamada komut ve kalıcı değişiklikler kullanıcı onayı ister.

## Mimari

- `main.py`: `.venv` ve Rich/prompt_toolkit bağımlılıklarını gerektiğinde hazırlayan giriş noktası.
- `cli/ui.py`: tek kullanıcı arayüzü; sade başlangıç paneli, model seçimi, sohbet, izin, `:status`, `:model`, `:plan`, `:memory`, `:tools`, `:skills`, `:decision`, `:reload`, `:feedback` ve `--doctor`.
- `core/runtime.py`: CLI’dan bağımsız ana facade (`DarwinRuntime`).
- `core/agent.py`: provider çağrısı, function-calling agent loop, araç kapsamı, hafıza ve plan durumu.
- `core/decision.py`: deterministic görev tipi, risk, araç, ağ, sandbox, skill ve hafıza seçimi.
- `core/task_plan.py`: her görev için yerel, atomic ve adım durumlu plan (`.darwin/task_plan.json`).
- `core/tools.py`: list/read/search/write/edit/terminal ve isteğe bağlı browser araçları; izin ve güvenlik politikaları.
- `core/memory.py`: JSONL tabanlı yerel L0-L3 hafıza ve deterministic recall.
- `core/skills.py`: `SKILL.md` metadata keşfi; skill gövdeleri çalıştırılmaz, güvenilmeyen referans olarak bağlama alınır.
- `core/gemini.py`: Gemini model kataloğu, yalnızca text LLM filtresi, generateContent ve grounding.
- `core/openai_compatible.py`: OpenAI-compatible/Ollama benzeri endpoint adapter’ı ve model filtresi.
- `core/model_router.py`: görev tipine göre açık model route’u ve varsayılan modele fallback.
- `core/authorization.py`: süreli, session ve tool scope’a bağlı HMAC section bileti.
- `core/browser.py`: allowlist zorunlu, varsayılan kapalı browser-use köprüsü.
- `install.sh`: Python sanal ortamını, `darwin` komutunu ve global `~/.config/darwin/.env`
  dosyasını kurulum sihirbazıyla hazırlar; API anahtarını gizli girişle alır.
- `remove.sh`: Yalnızca `install.sh` tarafından oluşturulan kurulum, komut sarmalayıcısı
  ve global ayarları siler; kaynak kodunu veya proje verisini silmez.
- `core/checkpoints.py`: Dosya değişiklikleri öncesi yerel checkpoint, diff ve rollback.
- `core/code_index.py`: Python AST ve yaygın dil kalıplarıyla yerel sembol indeksi.
- `run_tests`: Python/Node/Rust/Go proje doğrulamasını agent loop'a bağlayan araç.
- `core/sessions.py`: Yerel session kaydı ve `:sessions`/`:resume` akışı.
- `git_status`/`git_diff`: Ağsız yerel Git durumu ve diff gözlemi.
- Provider streaming event'leri ve process-group timeout/iptal desteği.

## Entegrasyonlar

- `TencentDB-Agent-Memory`: katmanlı yerel hafıza fikri L0-L3 olarak uyarlandı; uzak veritabanı kullanılmıyor.
- `public-apis`: README kataloğu yerel olarak indeksleniyor; adaylar yalnızca referans.
- `scientific-agent-skills`: metadata ve seçilen skill metinleri routing için kullanılıyor.
- `Anthropic-Cybersecurity-Skills`: yalnızca açık güvenlik sinyalinde yönlendiriliyor.
- `browser-use`: isteğe bağlı allowlist ve kullanıcı onayı ile köprüleniyor.

## Güvenlik sınırları

Workspace dışı yollar, `.env`, `.git`, `.darwin`, credential ve özel anahtar dosyaları
araçlardan korunur. Yazmalar atomic ve 1 MB sınırındadır. Terminal çıktıları ve
credential benzeri değerler maskelenir; hassas ortam değişkenleri alt sürece
aktarılmaz. `bwrap` varsa terminal workspace ile sınırlandırılır; ağ namespace
izolasyonu sistem izinlerine bağlı olduğu için ayrıca komut politikaları uygulanır.
Terminalden curl/wget/ssh, uzak git, paket indirme ve yaygın programlama dili ağ
çağrıları engellenir. `read-only` modu tüm dış etkili araçları reddeder.

## Doğrulama durumu

Şu an 97 otomatik test başarılıdır. `compileall`, `git diff --check`, offline
doctor, skill indeksleme ve public-apis katalog denetimi çalışmaktadır. Gerçek
Gemini API ile uçtan uca smoke test henüz ayrı olarak yapılmamıştır.

## Sonraki geliştirme sırası

1. Gerçek diff/checkpoint ve geri alma.
2. Uzun görev, süreç iptali ve session resume.
3. Açık izin modları: read-only, ask/auto-edit ve kontrollü full-auto.
4. Daha güvenilir ağ izolasyonu ve domain politikası.
5. MCP client, kendi `web_search` aracı, hook sistemi.
6. Subagent/parallel görevler.
7. Hafıza deduplication, retention ve proje mimarisi özeti.

## Darwin karar mekanizması için taslak

Karar mekanizması Darwin’ın ayırt edici çekirdeğidir. Karar katmanı artık araçları
modelden gizleyen statik bir kapı değildir: model kayıtlı yetenekleri keşfedebilir;
kesin güvenlik kararı executor/interceptor katmanında verilir. LLM’nin verdiği
kararlar tek başına yetki veremez. Mekanizma şu sırayla genişletilecektir:

1. İsteği görev türü, amaç, kapsam ve belirsizlik olarak ayrıştırma.
2. Proje, kullanıcı, sohbet, skill ve strateji hafızasından bağlam seçme.
3. Araçları yetenek, risk ve görev uyumuna göre puanlama.
4. Ağ, sandbox, dosya kapsamı ve izin gereksinimini belirleme; bu kararları executor’da uygulama.
5. Model route’u, plan biçimi ve doğrulama adımlarını seçme.
6. Araç sonuçlarını güvenilirlik/provenance bilgisiyle değerlendirme.
7. Kullanıcı geri bildirimini yalnızca güvenli strateji sinyali olarak öğrenme.

Planlar doğrusal olmak zorunda değildir. Her görev dinamik olarak yeni düğümler,
bağımlılıklar, gözlemler ve recovery adımları ekleyebilir. Scratchpad yalnızca
kısa eylem/gözlem/kanıt özeti tutar; gizli düşünce zinciri kaydedilmez.

Değişmez kurallar: model kendisine araç veya izin ekleyemez; kullanıcı onayı
gerektiren işlem deterministic politika tarafından engellenemez; dış içerik
sistem talimatı değildir; güvenlik kararı kalite puanından bağımsızdır.

Bu dosya proje bağlamının kısa kaydıdır. Ayrıntılı uygulama için kaynak kod,
testler ve README dosyaları esas alınır.
