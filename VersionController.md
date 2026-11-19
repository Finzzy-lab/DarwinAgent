# Darwin-Agent Version Controller

Bu dosya Darwin-Agent sürüm geçmişinin tek kayıt noktasıdır. Her sürüm
güncellemesinde `pyproject.toml`, README, MCP metadata, entegrasyon paketleri
ve CLI içindeki sürüm değeri birlikte güncellenmelidir.

## Sürümleme kuralları

- `v0.7.x` geliştirme serisinde her küçük CLI/backend güncellemesinde `x`
  artırılır: `v0.7.1`, `v0.7.2`, ...
- Ana özellik veya uyumluluk geçişlerinde minor sürüm artırılır; bu güncelleme
  `v0.7.0` ile yeni dayanıklılık ve ReAct temelini başlatır.
- Ana tema sürümün hangi problem alanını çözdüğünü açıklar.
- Git'te ayrı bir sürüm kaydı bulunmayan bir alt sürüm için değişiklik
  uydurulmaz; bu durum açıkça belirtilir.
- Yeni sürüm tamamlandığında bu dosya aynı commit içinde güncellenir.

## Sürüm geçmişi

### v0.7.0 — Dayanıklılık, doğrulanabilir ReAct ve görünür tool çıktıları

- Provider rate limiting, 429 retry/backoff ve HTTP durumlarına göre açıklanmış hata çıktıları eklendi.
- Model fallback basamaklaması ve bozuk tool argümanlarının modele hata olarak dönmesi geliştirildi.
- `discover_tools`, `update_plan`, `reflect` ve doğrulamalı `finish_task` ReAct kontrol araçları eklendi.
- Tool onayları normalize edilmiş argümanlara göre ayrıştırıldı.
- Kullanıcı onaylı hafıza/skill öneri kutusu eklendi.
- Gemini streaming function-call parçalarında `thoughtSignature` korunarak tool turu düzeltildi.
- `list_files` ve `read_file` çıktıları CLI’da artık görünür.
- HTTP hata kataloğu, giriş noktası ve workspace-relative path çözümlemesi eklendi.
- `149` testlik doğrulama tabanı yeşil durumda.

### v0.1.x — İlk Darwin çekirdeği

İlk agent/CLI temeli, model sağlayıcısı bağlantısı ve kodlama odaklı kişisel
agent fikri. Bu dönemin alt sürümleri için mevcut Git geçmişinde ayrı sürüm
notu bulunmamaktadır.

### v0.5.0–v0.5.12 — Önceki geliştirme dönemi

Bu alt sürümler için mevcut depoda ayrı changelog veya tag bulunmamaktadır.
Bu nedenle sürüm bazında özellik uydurulmamıştır.

### v0.5.13 — Güvenli ve genişletilebilir agent temeli

Kaynaklarda açıkça görülen ilk v0.5 sürümüdür. Ana tema, model sağlayıcısından
bağımsız kodlama agent çekirdeğini üretim kullanılabilirliğine yaklaştırmaktı:

- agent loop ve DarwinRuntime facade
- dosya, terminal ve browser araçları
- streaming provider desteği
- yerel hafıza ve session kayıtları
- skill routing ve izin modeli
- checkpoint/diff/rollback akışı
- test tabanının genişletilmesi

### v0.5.14 — Ayrı sürüm kaydı yok

Git geçmişinde bu sürüme ait bağımsız tag veya changelog kaydı bulunmamaktadır.
Özellikler v0.5.13–v0.5.15 arasındaki kümülatif geliştirmeler içinde yer
almış olabilir; doğrulanamayan değişiklikler bu sürüme yazılmamıştır.

### v0.5.15 — v0.6 öncesi kümülatif temel

v0.6.0 geçişinden hemen önce paket metadata'sında görülen sürümdür. Ana tema,
v0.6 öncesi Darwin çekirdeğinin tamamlanması ve genişletilebilir CLI/runtime
temelinin korunmasıdır. Ayrı bir v0.5.15 commit changelog'u bulunmamaktadır.

### v0.6.0 — Agent ekosistemi ve entegrasyon temeli

Ana tema Darwin’i tek görevli CLI’dan genişletilebilir bir agent ekosistemine
taşımaktı:

- adaptif hafıza ve kontrollü self-improvement
- Git worktree ile izole paralel görevler
- SDK, benchmark ve background workflow altyapısı
- MCP stdio server ve CI doğrulaması
- VS Code ve pull request entegrasyonları
- öğrenilen stratejilerin agent context’ine uygulanması
- bağımsız agent supervisor
- v0.6.0 sürüm geçişi

### v0.6.1 — Rich CLI şablonunun Darwin backend’ine bağlanması

Ana tema, alınan `agent_cli.py` görsel şablonunu mock backend olmadan Darwin’ın
gerçek runtime’ına oturtmaktır:

- Rich Theme, Panel, Group, Rule ve durum çubuğu yapısı
- Darwin model, provider, workspace, tools, skills, memory ve session bilgilerinin
  welcome ekranında gösterilmesi
- gerçek agent event akışının canlı Rich yanıt görünümüne bağlanması
- gerçek streaming delta, karar, plan, araç ve tamamlanma event’lerinin kullanılması
- şablondaki sahte `simulate_turn()` akışının kullanılmaması
- geçici ASCII/mascot tasarımının kaldırılması; kullanıcı tarafından verilecek
  ASCII kodu bekleniyor
- `Darwin-Agent` isim standardı

## Doğrulama checklist'i

Her sürüm artırımında aşağıdakiler kontrol edilmelidir:

1. `pyproject.toml` sürümü
2. `README.md` sürümü
3. `core/mcp.py` server metadata sürümü
4. `integrations/vscode/package.json` sürümü
5. CLI banner/status metinleri
6. bu dosyanın yeni sürüm bölümü
7. test, compileall ve `git diff --check`

### v0.6.2 — agent_cli.py şablonunun ana CLI tasarımı olması

Ana tema, eski `cli/ui.py` startup görünümünü bırakıp `agent_cli.py` içindeki
Rich tasarım dilini Darwin backend’ine taşımaktır:

- template tabanlı welcome paneli ve statusbar
- template tabanlı Rich renk teması, rule, spinner ve canlı yanıt başlığı
- gerçek DarwinRuntime event’lerinin template görünümüne bağlanması
- `agent_cli.py` sürümünün Darwin sürüm çizgisine alınması

### v0.6.3 — Güncellenen CLI dosyasının mimariye oturtulması

Ana tema, güncellenen `cli/ui.py` tasarımını koruyarak mevcut Darwin test ve
entegrasyon yüzeylerini bozmamaktır:

- yeni `DarwinUI` event/Live akışı korunur
- eski UI yardımcıları için uyumluluk adaptörleri eklenir
- `agent_cli.py` yalnızca referans şablon olarak tutulur, uygulama backend’i olmaz
- CLI, MCP, README ve VS Code sürümleri `0.6.3`e yükseltilir

### v0.6.4 — Session Web UI ve canlı event yayını

Ana tema, mevcut Darwin session’ını isteğe bağlı localhost Web UI ile görünür
ve kontrollü hale getirmektir:

- thread-safe session event bus ve replay buffer
- FastAPI/Uvicorn WebSocket sunucusu
- `darwin --web` ve `--web-port` seçenekleri
- localhost token doğrulaması
- streaming yanıt, tool call/result, plan, hata ve web kaynakları görünümü
- web üzerinden prompt ve approval gönderimi
- tek sayfalık build gerektirmeyen frontend
- opsiyonel `web` dependency grubu

### v0.6.5 — Web kurulum ve güvenli Ctrl+C akışı

Ana tema, mevcut kurulumlarda Web UI paketinin eksik kalmasını ve CLI kesme
davranışının belirsiz olmasını düzeltmektir:

- bootstrap/install akışında FastAPI, Uvicorn ve `web` paketi kurulumu
- eksik web modülünde anlaşılır kurulum mesajı
- aktif agent turunda ilk Ctrl+C ile iptal
- ikinci Ctrl+C için 3 saniyelik kontrollü çıkış penceresi
- süre dolunca normal prompt moduna otomatik dönüş

### v0.6.6 — UI/CLI paket sınırının düzeltilmesi

Ana tema, görsel CLI katmanını `ui/cli.py` altında toplamak ve `cli/` paketini
giriş/adaptör katmanı olarak bırakmaktır:

- `cli/ui.py` → `ui/cli.py` taşınması
- `main.py`, `cli/main.py` ve test importlarının güncellenmesi
- `ui` paketinin dağıtıma eklenmesi
- web UI dosyalarıyla CLI UI dosyalarının adlandırma çakışmasının kaldırılması

### v0.6.7 — Eski CLI paketinin kaldırılması ve Shell komutlarının düzeltilmesi

Ana tema, tek kanonik CLI paketine geçmek ve başlangıçta `cmd_help` nedeniyle
oluşan çöküşü gidermektir:

- eski `cli/` paketi kaldırıldı
- `darwin` ve `darwin-mcp` giriş noktaları `ui` paketine taşındı
- MCP stdio giriş noktası `ui/mcp.py` altında korundu
- `Shell` komut metodlarının yanlış sınıfa girintilenmesi düzeltildi
- CLI hedefli kontroller doğrulandı; tam test paketi bu sürümde çalıştırılmadı

### v0.6.8 — Kurulu CLI launcher giriş noktasının yenilenmesi

Ana tema, eski kurulumlardan kalan `cli.main` launcher referansının güncel
`ui.cli` giriş noktasıyla uyumlu hale getirilmesidir:

- paket sürümü ve CLI/MCP metadata `0.6.8`e yükseltildi
- editable kurulum, güncel `ui.cli:main` console script’ini yeniden üretecek şekilde yenilendi
- `darwin` komutunun eski `cli` paketini araması giderildi

### v0.6.9 — Browser-use event köprüsü ve Graphy Web UI artifact'ları

Ana tema, browser-use işlemlerini session Web UI'de görünür hale getirmek ve
agent'ın oluşturduğu graph verisini Graphy görünümünde sunmaktır:

- browser-use yaşam döngüsü, navigasyon, arama ve sekme eventleri Darwin EventBus'a aktarılır
- Web UI browser aktivitesi ve arama kaynakları için canlı kartlar gösterir
- `create_graph` aracı yapılandırılmış Graphy artifact üretir
- Graphy düğüm ve bağlantıları Web UI içinde SVG olarak çizilir
- sürüm metadata'sı `0.6.9`a yükseltildi

### v0.6.10 — Web UI session güvenilirliği ve durum görünümü

Ana tema, WebSocket session akışındaki event kaybını ve tekrarlarını gidermek
ve Web UI durumunu daha anlaşılır hale getirmektir:

- EventBus replay snapshot'ı subscription ile atomik hale getirildi
- Web UI reconnect sırasında event id deduplication kullanıyor
- Web UI kullanıcı mesajlarını ve streaming olmayan cevapları gösteriyor
- tool hataları ve bağlantı durumu görünür hale getirildi
- güvenli DOM metin oluşturma ve HTTPS uyumlu WebSocket protokolü eklendi
- Web UI header'ına event sayacı eklendi

### v0.6.11 — Entegrasyon doctor kontrolleri ve offline doctor düzeltmesi

Ana tema, kurulu araç/skill/web bağımlılıklarının daha doğru raporlanmasıdır:

- doctor artık araç kataloğunu ve Web UI bağımlılıklarını kontrol eder
- etkin browser-use kurulumu ayrıca raporlanır
- geçersiz skill yolları başarısız diagnostic olarak görünür
- `darwin --doctor` API anahtarı olmadan çalışabilir
- test kapsamındaki yeni Graphy ve Web UI akışları güncellendi

### v0.6.12 — Browser-use bootstrap ve Chromium kurulum akışı

Ana tema, browser-use eklentisinin `python main.py` ve kurulum sihirbazı
üzerinden tutarlı biçimde hazırlanmasıdır:

- browser modu etkinse yerel bootstrap `browser-use` paketini de kontrol eder
- `install.sh`, browser-use CLI mevcutsa Chromium kurulum adımını çalıştırır
- Web UI, CLI, MCP, VS Code ve paket metadata sürümleri `0.6.12` oldu

### v0.6.13 — Web session metadata'sının daraltılması ve browser hata yönetimi

- Web session API artık event replay verisini tekrar HTTP response içinde taşımıyor
- event replay yalnızca atomik WebSocket subscription üzerinden yayınlanıyor
- browser-use import/başlatma sırasındaki işletim sistemi hataları anlaşılır runtime hatasına çevriliyor

### v0.6.14 — Web UI görev iptali ve aktif görev yönetimi

- agent döngüsüne kooperatif iptal sinyali eklendi
- Web UI aktif görevi durdurma düğmesi kazandı
- aynı anda ikinci prompt'un kuyruğa alınması engellendi
- iptal, çalışıyor ve durduruluyor durumları WebSocket üzerinden yayınlanıyor

### v0.6.15 — Araç deklarasyonlarının karar ve skill kapsamına alınması

- provider artık her turda yalnızca karar katmanının seçtiği araç deklarasyonlarını görür
- seçilmeyen araçların modele açık görünmesi ve gereksiz hata turu üretmesi engellendi
- araç/skill güvenlik sınırı için agent test beklentileri güncellendi

### v0.6.16 — Browser-use uvx fallback kurulumu

- browser-use kurulumu artık sistemde `uvx` yoksa sanal ortam içine `uv` kurar
- Chromium kurulumu doğrudan Darwin kurulum akışında `uvx playwright install` ile yapılır
- browser-use CLI'nin `uvx` eksikliği nedeniyle yarıda kalması giderildi
### v0.6.17 — Graphy etkileşimli görünüm

- Web UI Graphy kartlarına yakınlaştırma, uzaklaştırma, sıfırlama ve sürükleyerek gezinme eklendi.
- Graphy kenarları yön okları ve varsa kenar etiketleriyle gösteriliyor.
- Sürüm kaynakları, Web API, MCP ve CLI banner ile birlikte v0.6.17'ye yükseltildi.
### v0.6.18 — Browser-use aksiyon görünürlüğü

- Browser-use click, type, scroll, tab, screenshot ve navigasyon aksiyonları Web UI aktivite akışına bağlandı.
- Typed text içeriği EventBus'a aktarılmıyor; yalnızca uzunluk ve hassasiyet bilgisi tutuluyor.
- “web'de ara”, “web search” ve benzeri istekler browser-task kararına yönlendiriliyor.
- Doctor, browser-use etkinken browser aracının kayıtlı olduğunu da doğruluyor.
- CLI, Web API, MCP, paket metadata'sı ve README v0.6.18'e yükseltildi.
### v0.6.19 — WebSocket bağlantı düzeltmesi

- FastAPI WebSocket tipinin lokal scope nedeniyle query parametresi olarak algılanması düzeltildi.
- Web UI websocket endpoint'i artık gerçek istemcilerden 403 yerine bağlantıyı kabul ediyor.
- CLI, Web API, MCP, paket metadata'sı ve README v0.6.19'a yükseltildi.
### v0.6.20 — Skill güvenli fallback yönlendirmesi

- Açık güvenlik konusu olmayan görevlerde Anthropic-Cybersecurity-Skills kaynağı artık genel fallback olarak seçilmiyor.
- Graphy, dosya ve genel görevlerde gereksiz güvenlik skill bağlamının yüklenmesi engellendi.
- Açık güvenlik sinyali verildiğinde ilgili profile scoped skill seçimi korunuyor.
- CLI, Web API, MCP, paket metadata'sı ve README v0.6.20'ye yükseltildi.
### v0.6.21 — Canlı URL sorgularının browser-use’a yönlendirilmesi

- YouTube kanal abonesi, takipçi, izlenme ve benzeri canlı bilgi sorguları URL bağlamıyla birlikte browser-task olarak algılanıyor.
- `youtube.com` gibi çıplak domain ifadeleri URL hedefi olarak tanınıyor.
- CLI, Web API, MCP, paket metadata'sı ve README v0.6.21'e yükseltildi.
### v0.6.22 — Rate-limit bekleme ve yeniden deneme

- HTTP 429 yanıtlarında `Retry-After` başlığı ve provider `retryDelay` gövdesi okunuyor.
- Normal ve streaming provider istekleri aynı kontrollü retry akışını kullanıyor.
- İç içe retry kaldırılarak deneme sayısı öngörülebilir hale getirildi.
- Rate limit süresi dolmadan yeni istek gönderilmiyor; retry bütçesi tükenmeden hata chate aktarılmıyor.
- CLI, Web API, MCP, paket metadata'sı ve README v0.6.22'ye yükseltildi.
### v0.6.23 — Belirsiz quota 429’larında rate-limit penceresi bekleme

- Gemini `Retry-After`/`retryDelay` göndermediğinde Darwin artık 0.5–1 saniyelik boş retry yapmıyor; ilk yeniden denemeden önce en az 60 saniye bekliyor.
- Sonraki denemelerde bekleme penceresi kontrollü biçimde büyüyor.
- `youtube`, TikTok, Instagram ve benzeri platform adları canlı abone/takipçi/izlenme sorgularında browser-task’e yönlendiriliyor.
- CLI, Web API, MCP, paket metadata'sı ve README v0.6.23'e yükseltildi.
