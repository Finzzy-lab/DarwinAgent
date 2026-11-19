# Darwin-Agent v0.7.0

Kodlama odaklı, model sağlayıcısından bağımsız kişisel AI agent.

Darwin; agent loop, dosya/terminal araçları, dinamik LLM model seçimi, yerel
katmanlı hafıza, skill routing ve güvenlik izinleriyle çalışır. İlk arayüz CLI,
çekirdek ise [core/runtime.py](core/runtime.py) içindeki `DarwinRuntime` facade’ıdır.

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
Agent döngüsünde `discover_tools`, `update_plan`, `reflect` ve `finish_task` kontrol
araçları bulunur; `finish_task` kanıt ve tamamlanmış plan adımı olmadan başarılı
bitirişe izin vermez. Tool argümanları bozuksa hata modele gözlem olarak döndürülür.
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

Detaylı kullanım ve güvenlik sınırları için [README_v0.1.md](README_v0.1.md),
proje bağlamı için [DARWIN_CONTEXT.md](DARWIN_CONTEXT.md),
depo entegrasyonları için
[Architecture/REPOSITORY_INTEGRATION.md](Architecture/REPOSITORY_INTEGRATION.md)
dosyalarına bakın.
Kişiselleştirme ve kontrollü self-improvement tasarımı için
[DARWIN_ADAPTIVE_ARCHITECTURE.md](DARWIN_ADAPTIVE_ARCHITECTURE.md) dosyasına bakın.

## Test

```bash
python3 -m unittest discover -s tests -q
```

İsteğe bağlı dayanıklılık ayarları: `DARWIN_MIN_REQUEST_INTERVAL` (saniye),
`DARWIN_MODEL_FALLBACKS` (virgülle ayrılmış model kimlikleri) ve mevcut
`DARWIN_RETRY_ATTEMPTS`.
