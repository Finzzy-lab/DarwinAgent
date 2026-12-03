# Darwin-Agent v0.8.4
Kodlama odaklı, model sağlayıcısından bağımsız kişisel AI agent.

Geliştirme fazları ve doğrulama kapıları için [Darwin geliştirme rotasına](DARWIN_ROADMAP.md) bakın.

Darwin; agent loop, dosya/terminal araçları, dinamik LLM model seçimi, yerel
katmanlı hafıza, skill routing ve güvenlik izinleriyle çalışır. İlk arayüz CLI,
çekirdek ise [core/runtime.py](core/runtime.py) içindeki `DarwinRuntime` facade’ıdır.

## Mimari özeti

```text
Kullanıcı / CLI / SDK / MCP / Web
              |
        DarwinRuntime
              |
  DecisionEngine + SkillRegistry
              |
       Agent yürütme döngüsü
              |
  ToolRegistry + Provider (Gemini/OpenAI)
       |                 |
  izin/path/sandbox   function-call/stream
              |
       plan + event + memory
```

Darwin’da model yalnızca öneri üretir. Araç yetkisini `DecisionEngine` ve
`ToolRegistry` sınırlar; kullanıcı onayı, path güvenliği, salt-okuma modu ve
terminal sandbox’ı executor katmanında uygulanır. Skill içerikleri ve araç
çıktıları güvenilmeyen bağlamdır; sistem kurallarını veya izinleri değiştiremez.

## Gemini ile gerçek aksiyon akışı

1. `GEMINI_API_KEY` yerel `.env` dosyasından okunur; anahtar Git’e alınmaz.
2. Darwin isteği analiz eder ve yalnızca uygun araç declarations listesini
   Gemini’ye gönderir.
3. Gemini function-call üretirse Agent bunu `ToolRegistry` üzerinden çalıştırır.
4. Dosya yazma, terminal, browser ve Git işlemleri bağımsız güvenlik/approval
   kontrollerinden geçer.
5. Araç sonucu tekrar modele gözlem olarak gönderilir; model sonucu görmeden
   tamamlandı diyemez.
6. Son model yanıtında plan adımları ve araç sonuçları doğrulanır; hata varsa
   plan başarısız kalır.

Gerçek dosya veya terminal aksiyonu için istek açıkça aksiyon içermelidir;
yalnızca “kodu açıkla” gibi istekler salt yanıt olarak kalır.

## Araç ve skill katmanları

| Katman | Sorumluluk |
| --- | --- |
| `DecisionEngine` | İstek türünü, riskini ve başlangıç araç kapsamını seçer |
| `SkillRegistry` | Yerel skill metadata’sını index’ler ve ilgili referansları seçer |
| `Agent` | Gemini/OpenAI yanıtlarını bounded ReAct döngüsünde işler |
| `ToolRegistry` | Path, approval, read-only, sandbox ve gerçek araç yürütmesini uygular |
| `TaskPlanStore` | Plan adımlarını ve doğrulanmış araç sonuçlarını yerelde tutar |
| `EventBus` | CLI/Web/SDK için karar, tool-call, sonuç ve hata olaylarını yayınlar |

Yeni bir araç eklerken declaration, executor, izin/risk sınıfı, hata davranışı
ve regresyon testi birlikte eklenmelidir. Yeni bir skill eklerken ise skill
metadatası, kaynak güven sınırı, routing testi ve prompt-injection testi birlikte
değerlendirilmelidir.

Memory davranışı `DARWIN_MEMORY_MODE` ile seçilebilir: `full` okur ve yazar,
`reference-only` yalnızca mevcut memory’leri okur, `temporary` memory ve session
kaydını kapatır, `disabled` ise memory personalization’ını tamamen kapatır.
Memory retrieval, uygun olduğunda lexical ve yerel embedding skorlarını birlikte
kullanır; aynı kapsam ve başlık altında çelişen aktif kayıtlar context’te işaretlenir.
İsteğe bağlı provider curator’ı etkinleştirmek için `DARWIN_MEMORY_CURATOR=1`
kullanılabilir; curator yalnızca onay bekleyen proposal üretir.
Web UI ve CLI üzerinden aktif saved memory’ler listelenebilir, düzenlenebilir,
unutulabilir ve version/source geçmişi incelenebilir.
Bir memory için “bir daha kullanma” suppression’ı uygulanabilir; bu işlem
memory kaynağını ve geçmişini silmeden retrieval’dan çıkarır.
İlgili geçmiş konuşmalar da sınırlı ve redacted referanslar olarak kullanılabilir;
temporary/disabled modları bu geçmiş bağlamını kullanmaz.
Memory modu çalışma sırasında CLI’de `/memory-mode`, Web UI’daki Memory modu
seçicisi veya Web API üzerinden değiştirilebilir.
`temporary` dışındaki mod seçimleri workspace’in `.darwin/memory_mode.json`
dosyasına güvenli biçimde kalıcılaştırılır.
“Bunu hatırla”, “şunu unutma” ve “remember this” ifadeleri explicit memory
proposal’ına dönüştürülür; proje bağlamı varsa workspace scope kullanılır.
“Bunu unut”, “bir daha kullanma” ve “forget this” ifadeleri eşleşen memory’leri
kaynak/geçmişi koruyarak retrieval’dan çıkarır.
Web UI pending memory önerilerini onaylama ve reddetme akışını da gösterir.
`/memory-summary` ve `/api/memory/summary` aktif memory’leri kategori, scope,
confidence ve pending/suppressed sayaçlarıyla özetler.
Retrieval sıralaması artık güncellik sinyalini de confidence, importance ve
scope ağırlıklarıyla birlikte kullanır.
Web memory paneli proposal ve summary verilerini canlı olarak yeniler.

Darwin aynı zamanda kontrollü kişiselleştirme altyapısına sahiptir. Açık kullanıcı
tercihlerini ve proje sinyallerini `.darwin/profile` altında saklar; görev sonuçlarını
ölçer ve strateji deneylerini kanıt oluşmadan aktif hale getirmez. `:profile`,
`:confirm`, `:forget`, `:evaluations` ve `:experiments` komutlarıyla öğrenilen
tercihler ve deneyler denetlenebilir.

## Hızlı başlangıç

Kurulum sihirbazıyla terminalden her klasörde `darwin` komutunu kullanabilirsiniz.
Sihirbaz sağlayıcıyı, API anahtarını ve güvenlik tercihlerini sorar; anahtarı
ekrana yazmadan global `.env` dosyasına kaydeder:

Kurulum sihirbazı standart terminal girişleriyle çalışır; sağlayıcı için `1` veya
`2`, onaylar için `y` veya `n` girilir.

Dosya değişikliklerinden önce otomatik checkpoint alınır. Sohbet içinde `:diff`
ile son farkı, `:rollback <checkpoint-id>` ile onaylı geri almayı kullanabilirsiniz.
`inspect_codebase` aracı Python AST ve yaygın dil kalıplarıyla sınıf/fonksiyon
sembollerini yerel olarak çıkarır.
`run_tests` aracı Python, Node, Rust ve Go projelerinde uygun doğrulama komutunu
seçip sonucu agent loop'a geri verir.
`git_status` ve `git_diff` araçları yerel depo durumunu ağ erişimi olmadan inceler.
Gemini ve OpenAI-uyumlu yanıtlar desteklenen endpoint'te streaming olarak CLI'a aktarılır;
terminal komutları timeout ve process-group iptaliyle sınırlandırılır.
Provider çağrıları isteğe bağlı minimum aralıkla hızlandırılır/sınırlandırılır;
429 kota hataları yeniden denenir, 400 geçersiz istekleri yeniden denenmez. Route
modeli başarısız olduğunda `DARWIN_MODEL_FALLBACKS` basamakları ve varsayılan model
sırayla denenir.
Agent döngüsünde `discover_tools`, `update_plan` ve `reflect` kontrol araçları
bulunur. Agent, araç sonuçları ve tamamlanmış plan adımlarına göre normal model
yanıtında görevi kapatır; tool argümanları bozuksa hata modele gözlem olarak döndürülür.
Onaylar araç adına değil, normalize edilmiş argümanlara göre oturum içinde önbelleğe
alınır.
Headless kullanım için `core.sdk.DarwinSDK`, araç entegrasyonu için transport-neutral
`core.mcp.MCPBridge`, kalite karşılaştırması için `core.benchmark.BenchmarkRunner`
bulunur. Paralel işler Git worktree izolasyonu kullanabilir.
MCP host bağlantısı için `darwin-mcp --workspace <klasör>` newline-delimited
JSON-RPC stdio sunucusunu başlatır; stdio modu varsayılan olarak salt-okumadır.
VS Code entegrasyonu [integrations/vscode](integrations/vscode) altındadır.
PR oluşturma `gh` CLI üzerinden yapılır ve Darwin onayı olmadan uzak depoya
işlem göndermez.
Session kayıtları yerelde tutulur; `:sessions` ile listelenir ve `:resume <id>`
ile sürdürülebilir.
Kullanıcı onaylı hafıza ve skill adayları `.darwin/suggestions.json` altında bekler;
runtime `list_suggestions`, `approve_suggestion` ve `reject_suggestion` ile yönetilir.
Paralel veya uzun süren görevler için karar kapsamına alınan Git worktree
araçları izole çalışma alanı oluşturabilir.

```bash
chmod +x install.sh
./install.sh
export PATH="$HOME/.local/bin:$PATH"  # gerekirse ~/.bashrc içine ekleyin
darwin
```

Kurulum sırasında tarayıcı desteğini de eklemek için `DARWIN_INSTALL_BROWSER=1 ./install.sh`
çalıştırın. API anahtarını kurulum scriptine değil, `~/.config/darwin/.env` dosyasına
veya çalışma klasörünüzdeki `.env` dosyasına yazın. Örnek global ayarı kopyalamak için:

Kurulumla oluşturulan sanal ortamı, `darwin` komutunu ve global ayarları kaldırmak
isterseniz kaynak kodundayken `./remove.sh` çalıştırın. Script kaynak koduna ve
proje klasörlerine dokunmaz; silme öncesinde `REMOVE` onayı ister.

```bash
cp ~/.config/darwin/.env.example ~/.config/darwin/.env
${EDITOR:-nano} ~/.config/darwin/.env
```

Elle çalıştırmak da mümkündür:

```bash
cd Darwin
cp .env.example .env
# .env içine GEMINI_API_KEY ekleyin
python3 main.py
```

İlk açılışta sağlayıcı kataloğundan metin üreten LLM modeli seçilir ve `.env`
içine kaydedilir. Sonraki açılışlarda kayıtlı model doğrudan kullanılır.

Karar mekanizmasını API çağrısı yapmadan incelemek için:

```bash
python3 main.py --analyze "testleri çalıştır ve dosyayı düzelt"
```

Detaylı kullanım ve güvenlik sınırları için proje bağlamı
[DARWIN_CONTEXT.md](DARWIN_CONTEXT.md) dosyasına bakın.
Depo entegrasyonları ve eski mimari araştırmaları artık Git dışında tutulan
`archive/` klasöründedir.
Kişiselleştirme ve kontrollü self-improvement tasarımı için
[DARWIN_ADAPTIVE_ARCHITECTURE.md](DARWIN_ADAPTIVE_ARCHITECTURE.md) dosyasına bakın.

## Test

```bash
python3 -m unittest discover -s tests -q
```

## Sürümleme

Patch sürümünü artırıp çalışma ağacındaki değişiklikleri aynı Git commit’ine
almak için:

```bash
python3 scripts/release_version.py --summary "Değişiklik özeti" --commit-all
```

Commit öncesi test, derleme ve diff kapılarını da çalıştırmak için:

```bash
python3 scripts/release_version.py --summary "Değişiklik özeti" --verify --commit-all
```

Yalnızca sürüm metadata’sını güncellemek, commit’i daha sonra inceleyerek
oluşturmak istersen `--commit-all` olmadan çalıştırabilirsin.

Minor sürüme geçerken patch otomatik olarak sıfırlanır:

```bash
python3 scripts/release_version.py --minor --summary "Yeni geliştirme serisi" --verify --commit-all
```

Yalnızca sürümle ilgili dosyaları stage edip commit etmek için komuta
`--commit` eklenebilir. Aynı release içindeki tüm kod ve test değişikliklerini
de commit etmek için `--commit-all` kullanılır. Script GitHub’a push yapmaz.

Mevcut sürüm metadata’sını değiştirmeden doğrulamak için:

```bash
python3 scripts/release_version.py --check
```

Commit edilmiş sürümü GitHub’a göndermek için önce dry-run, sonra açık onaylı
push kullanılır. Script repository oluşturmaz ve çalışma ağacı kirliyse durur:

```bash
python3 scripts/github_push.py --dry-run
python3 scripts/github_push.py --confirm
```

Shell üzerinden aynı akış için yerel yardımcı script de kullanılabilir. Script
`.gitignore`'da tutulur; çalışma alanında kalır, depoya eklenmez:

```bash
./scripts/github_push.sh
./scripts/github_push.sh --confirm
```

İsteğe bağlı dayanıklılık ayarları: `DARWIN_MIN_REQUEST_INTERVAL` (saniye),
`DARWIN_MODEL_FALLBACKS` (virgülle ayrılmış model kimlikleri) ve mevcut
`DARWIN_RETRY_ATTEMPTS`.
