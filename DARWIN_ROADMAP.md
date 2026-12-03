# Darwin geliştirme rotası

Bu belge, Darwin'ı güvenilir bir yapay zekâ ajanına dönüştürmek için sonraki
çalışmaları ölçülebilir kapılara böler. Her kod değişikliğinden sonra patch
sürümü artırılır; bir faz tamamlandığında minor sürüm kararı ayrıca verilir.

## Mevcut temel

- Agent loop; plan, tool scope ve cooperative cancellation ile çalışıyor.
- CLI, SDK, MCP ve Web arayüzleri aynı `DarwinRuntime` facade'ını kullanıyor.
- Dosya, terminal, workspace ve memory erişimlerinde path/izin sınırları var.
- SQLite memory lifecycle, proposal/approval, suppression, audit ve retrieval
  katmanları test ediliyor.
- Provider retry, fallback, rate-limit backoff ve streaming iptali mevcut.
- Sürüm metadata senkronizasyonu `scripts/release_version.py` ile yapılıyor.

## Fazlar ve tamamlanma kapıları

### Faz 0 — Git ve release disiplini

1. Çalışma ağacındaki değişiklikleri insan incelemesinden geçir.
2. `python3 scripts/release_version.py --check` temiz olmalı.
3. Tam test, `compileall` ve `git diff --check` geçmeli.
4. İlk kontrollü commit `--commit-all` ile oluşturulmalı; push yalnızca remote
   ve repository sahipliği doğrulandıktan sonra yapılmalı.

### Faz 1 — Provider güvenilirliği

1. Gemini ve OpenAI-compatible adapter'ları aynı cancellation, timeout ve hata
   sözleşmesine taşımaya devam et.
2. Gerçek HTTP response/stream kapanışı için integration testleri ekle.
3. Retry, fallback ve kullanıcı iptalinin tek bir görev sonucunda tutarlı
   (`completed`, `failed`, `cancelled`) kaldığını doğrula.

### Faz 2 — Agent doğruluğu

1. Tool sonucu ile plan adımı arasındaki kanıt zincirini genişlet.
2. Provider'ın boş, bozuk veya çelişkili function-call yanıtlarını güvenli
   gözlem olarak işle.
3. Eşzamanlı session, reset/resume ve runtime kapanışı için stres testleri ekle.
4. Başarı metriklerini yalnızca model metnine değil, doğrulanmış artifact ve
   tool sonuçlarına bağla.

### Faz 3 — Hafıza ve öğrenme sınırları

1. Curator proposal'larını gerçek kullanıcı akışında gözlemle; otomatik terfi
   olmadan approval/reject/forget davranışını koru.
2. Memory retrieval kalite benchmark'ı oluştur; yanlış hatırlama ve çelişki
   oranlarını ölç.
3. Export/import, encryption ve eski JSONL migration için bozuk veri testlerini
   genişlet.

### Faz 4 — Entegrasyon sözleşmeleri

1. SDK, MCP, Web ve VS Code çıktılarındaki `RunResult`, event ve hata şemasını
   tek sözleşmede sabitle.
2. Web/MCP kimlik doğrulama, read-only ve approval sınırlarını integration
   testleriyle doğrula.
3. Paket kurulumu ve Python 3.11–3.13 CI matrisini gerçek temiz ortamda çalıştır.

### Faz 5 — GitHub ve yayınlama

1. Repository adı, owner, default branch ve remote URL insan tarafından
   doğrulansın.
2. İlk push öncesi secret taraması ve `--commit-all` kapsam incelemesi yapılsın.
3. GitHub Actions yeşil olduktan sonra tag/release politikası belirlenmeli.

GitHub scripti hazır olduğunda bile push için `--confirm` gerekir; repository
oluşturma ve remote değiştirme işlemleri kapsam dışıdır.

## Her sürüm için zorunlu kapı

```bash
python3 scripts/release_version.py --summary "..." --verify
python3 -m unittest discover -s tests -q
python3 -m compileall -q .
python3 scripts/release_version.py --check
git diff --check
```

Sürüm dosyalarını ve tüm mevcut değişiklikleri aynı commit'e almak için son
komuta `--commit-all` eklenir. Script GitHub'a kendiliğinden push yapmaz.
