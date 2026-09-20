# Darwin — Modüler AI Agent Mimarisi

## Planlama & Yol Haritası Dokümanı

Bu doküman, Darwin'i bir "sohbet arayüzü"nden gerçek bir **AI Agent**'a
dönüştürecek planı ortaya koyar: neyi, neden, hangi sırayla ve nasıl
kodlayacağımızı tarif eder. Kod yazmadan önceki referans doküman budur;
her faz tamamlandıkça bu dosya güncellenir.

---

## 1. Vizyon

Darwin; hangi LLM sağlayıcısını (bulut ya da yerel) kullandığından bağımsız,
kendi kararlarını verebilen, araçlarla dünyaya dokunabilen ve zamanla
"hafızası" gelişen kişisel bir yapay zekâ ajanıdır. Temel tasarım sözü:

> **Çekirdek mantık hiçbir arayüze, hiçbir sağlayıcıya ve hiçbir sabit model
> listesine bağımlı olmayacak.**

---

## 2. "Agent" Nedir? — Bizi Sıradan Bir Chatbot'tan Ayıran Şey

Bir LLM'e mesaj gönderip yanıt almak başlı başına bir "ajan" yapmaz. Literatürde
ve pratikte bir sistemi **agent** yapan asgari gereksinimler şunlardır; Darwin'in
her fazı bu listedeki maddelerden birini/birkaçını hedefler:

| # | Gereksinim | Açıklama | Darwin'de karşılığı |
|---|---|---|---|
| 1 | **Algı–Karar–Eylem döngüsü** | Ajan sadece metin üretmez; girdiyi değerlendirir, bir eylem seçer (araç çağırma, doğrudan cevap, soru sorma), eylemin sonucunu tekrar değerlendirir. | `CoreEngine.chat()` içindeki tool-call döngüsü (ReAct) |
| 2 | **Araç kullanımı (tool use)** | Ajan kendi bilgisiyle sınırlı kalmaz; hesap makinesi, dosya sistemi, web, takvim, API'ler gibi dış dünyaya erişebilir. | `core/tools.py` — `ToolRegistry` |
| 3 | **Hafıza** | Kısa süreli (oturum içi konuşma geçmişi) ve uzun süreli (oturumlar arası kalıcı bilgi) hafıza olmadan ajan her seferinde "sıfırdan" başlar. | Faz 2/3 — bkz. §5.3 |
| 4 | **Planlama / çok adımlı görev yürütme** | Karmaşık bir isteği alt adımlara bölüp sırayla yürütebilme ("önce X'i bul, sonra Y'yi hesapla, sonra Z'yi yaz"). | Faz 3 — Planlayıcı katmanı |
| 5 | **Hedefe dayalı otonomi** | Ajan, kullanıcı her adımda onay vermeden, verilen hedefe ulaşana kadar araç çağırma/düşünme döngüsünü sürdürebilmeli (kontrollü sınırlar içinde). | `MAX_TOOL_ITERATIONS`, Faz 3'te "görev tamamlandı mı?" değerlendirmesi |
| 6 | **Geri bildirim & hata toparlama** | Bir araç hata verdiğinde ajan çökmemeli; hatayı yorumlayıp alternatif bir yol denemeli. | `Tool.run()` hata yakalama, Faz 2'de "yeniden dene" mantığı |
| 7 | **Şeffaflık / gözlemlenebilirlik** | Kullanıcı ajanın ne düşündüğünü, hangi aracı neden çağırdığını görebilmeli. | `EngineEvent` akışı (`tool_call`, `tool_result` olayları) |
| 8 | **Sağlayıcıdan bağımsızlık** | Ajanın "zekâsı" belirli bir şirketin modeline kilitli olmamalı. | Dinamik `ModelFetcher` + `adapters.py` |

Bu tablo aynı zamanda bir **kabul kriterleri listesi**dir: her faz sonunda
"bu maddelerden hangisini karşıladık?" diye kontrol edilecektir.

---

## 3. Faz Planı (Roadmap)

Darwin aşamalı olarak inşa edilecek; her faz bir önceki fazın üzerine
biner ve **her zaman çalışır durumda** bir sistem bırakır.

```
Faz 0  Mimari İskelet          [TAMAMLANDI - önceki teslimat]
Faz 1  Temel Ajan Döngüsü       <-- şu an planladığımız aşama
Faz 2  Hafıza & Kişiselleştirme
Faz 3  Planlama & Çok Adımlı Görevler
Faz 4  Genişletilmiş Araç Ekosistemi
Faz 5  Güvenlik, Gözlemlenebilirlik & Paketleme
```

### Faz 0 — Mimari İskelet (tamamlandı)
- Core/UI ayrımı
- `ProviderConfig` / `ModelFetcher` (sabit liste yok, canlı çekim)
- Sağlayıcı adaptörleri (OpenAI-uyumlu, Anthropic, Ollama)
- Temel `ToolRegistry` + 2 örnek araç
- Minimal CLI ve Jarvis tarzı GUI iskeleti

### Faz 1 — Temel Ajan Döngüsü (bir sonraki adım)
Amaç: Darwin'i "istek → tek yanıt" modelinden gerçek bir **ReAct döngüsüne**
taşımak ve günlük kullanımda güvenilir kılmak.

**Kapsam:**
1. **Sistem prompt mimarisi** — Ajanın kimliğini, davranış kurallarını ve
   araç kullanım politikasını (ne zaman araç çağırır, ne zaman çağırmaz)
   tanımlayan katmanlı bir prompt şablonu (persona + kurallar + araç listesi
   otomatik enjekte edilir).
2. **Sağlam tool-call döngüsü** — Mevcut `MAX_TOOL_ITERATIONS` sınırının
   yanına: sonsuz döngü tespiti (aynı aracı aynı argümanla art arda çağırma),
   zaman aşımı, kullanıcıya "şu an X yapıyorum" ara bildirimleri.
3. **Streaming yanıtlar** — Adaptörlere SSE/streaming desteği eklenmesi
   (OpenAI-uyumlu ve Anthropic için), `EngineEvent` tipine `assistant_delta`
   olayının eklenmesi; GUI'de "yazıyor..." hissi.
4. **Hata toparlama** — Bir araç veya API çağrısı başarısız olduğunda
   ajanın bunu kullanıcıya ham hata metni olarak değil, yorumlanmış ve
   (mümkünse) alternatif öneriyle sunması.
5. **Girdi/çıktı doğrulama** — Araç argümanlarının JSON-Schema'ya karşı
   doğrulanması (LLM'in geçersiz argüman üretmesi durumunda otomatik
   düzeltme isteği).
6. **Konuşma oturumu yönetimi** — Birden fazla bağımsız sohbet oturumu
   (CLI'de `/new`, GUI'de sekme/oturum listesi) — hafıza fazının temeli.

**Faz 1 kabul kriteri:** Kullanıcı karmaşık, çok adımlı olmayan ama
birden fazla araç gerektiren bir isteği ("bugünün tarihini bul ve buna
30 gün ekleyip söyle" gibi) kesintisiz, şeffaf ve hataya dayanıklı şekilde
tamamlatabilmeli.

### Faz 2 — Hafıza & Kişiselleştirme
- **Kısa süreli hafıza**: mevcut `history` listesinin token bütçesine göre
  özetlenmesi (çok uzayan konuşmalarda eski mesajları özetleyip sıkıştırma).
- **Uzun süreli hafıza**: oturumlar arası kalıcı, yerel bir depo (basit
  JSON/SQLite ile başlayıp isteğe bağlı vektör tabanlı aramaya evrilebilir).
  Core'da `MemoryStore` arabirimi tanımlanır; ajan cevap üretmeden önce
  ilgili hafıza kayıtlarını sorgulayıp bağlama ekler.
- **Kullanıcı profili**: tercihler, tekrar eden bilgiler (`config.py`'ye
  benzer ama kullanıcı verisi için ayrı, gizlilik bilinçli bir katman).

### Faz 3 — Planlama & Çok Adımlı Görevler
- Karmaşık istekler için önce bir **plan** (alt görev listesi) çıkaran
  ayrı bir "planlayıcı" adımı (aynı LLM'e farklı bir sistem promptuyla
  sorularak ya da kural tabanlı olarak), sonra bu planı sırayla yürüten
  bir yürütücü.
- Ara durum takibi: hangi alt görev tamamlandı, hangisi bekliyor, hangisi
  başarısız oldu — kullanıcıya ilerleme çubuğu/liste olarak gösterilir.
- "Görev tamamlandı mı?" değerlendirmesi — ajan kendi çıktısını kontrol
  edip gerekirse ek adım atar (self-check).

### Faz 4 — Genişletilmiş Araç Ekosistemi
- Dosya sistemi araçları (oku/yaz, güvenli sandbox içinde)
- Web arama / sayfa getirme aracı
- Yerel uygulama entegrasyonları (takvim, not defteri vb. — platforma göre)
- Araçların **izin sistemi**: hangi aracın onay gerektirdiği, hangisinin
  otomatik çalışabileceği (dosya silme vs. hesap makinesi farkı gibi)
- MCP (Model Context Protocol) uyumlu dış araç sunucularına bağlanabilme
  (böylece topluluk araçları hiç kod yazmadan Darwin'e eklenebilir)

### Faz 5 — Güvenlik, Gözlemlenebilirlik & Paketleme
- API anahtarlarının işletim sistemi anahtar zincirinde (keyring)
  saklanması (düz metin JSON yerine)
- Araç çağrılarının loglanması / denetim izi (audit log)
- Oran sınırlama, maliyet takibi (kaç token, hangi sağlayıcıya ne kadar
  harcandı)
- Tek dosya çalıştırılabilir paketleme (PyInstaller vb.) — GUI'nin
  kurulum gerektirmeden dağıtılabilmesi
- Temel otomatik test seti (adapter'lar için sahte/mock sağlayıcı sunucusu)

---

## 4. Ajanı "Ajan" Yapacak Teknik Gereksinimler

Faz planının arkasındaki teknik gerekçeler:

### 4.1 Karar Döngüsü (ReAct)
LLM'e her turda şu üç seçenek açık olmalı: *(a)* doğrudan yanıt ver,
*(b)* bir araç çağır ve sonucu bekle, *(c)* kullanıcıya netleştirici soru
sor. Bu üçü arasındaki seçim modele bırakılır (function-calling ile),
ama döngüyü kim yönetir, ne zaman durur, kaç kez tekrar edebilir — bunlar
**Core Engine'in sorumluluğu**dur, modele bırakılmaz. Aksi halde ajan
sonsuz döngüye girebilir ya da erken durabilir.

### 4.2 Durum Yönetimi
Bir ajanın "durumu" sadece mesaj geçmişi değildir: hangi araçların
kullanılabilir olduğu, hangi oturuma ait olduğu, kullanıcı tercihleri,
o anki görev planı (Faz 3) — hepsi tek bir yerde, UI'dan bağımsız
tutulmalı. Bu yüzden `CoreEngine` tüm bu durumun sahibi olacak şekilde
tasarlanmıştır; GUI/CLI sadece bu durumu okur/tetikler.

### 4.3 Araç Sözleşmesi (Tool Contract)
Her aracın: makine-okunur bir şeması (JSON Schema), insan-okunur bir
açıklaması ve öngörülebilir hata davranışı olmalı. Bu, hem LLM'in aracı
doğru çağırmasını hem de Core'un sonucu güvenle işlemesini sağlar.
`Tool` dataclass'ı ve `ToolRegistry` bu sözleşmeyi zorunlu kılar.

### 4.4 Sağlayıcı Soyutlaması
Ajan "zekâsının" hangi şirketten geldiği, ajan mantığını etkilememeli.
Bu yüzden `BaseChatAdapter` arabirimi: girdi olarak her zaman aynı
birleşik mesaj formatını alır, çıktı olarak her zaman aynı
`AdapterResponse` formatını döndürür — sağlayıcı farkı sadece adaptör
içinde kalır.

### 4.5 Gözlemlenebilirlik
Ajan "kara kutu" olmamalı. Her karar (araç çağrısı, sonucu, hata) bir
`EngineEvent` olarak dışarı akar; bu hem kullanıcı güvenini hem de
hata ayıklamayı sağlar. Faz 5'teki audit log, bu olay akışının kalıcı
hale getirilmiş versiyonudur.

### 4.6 Güvenli Otonomi Sınırları
Tam otonomi (ajanın sınırsızca kendi kendine adım atması) risklidir.
Bu yüzden: maksimum döngü sayısı, tekrar eden aynı-araç-çağrısı tespiti,
ve (Faz 4'te) "onay gerektiren" işlemler ayrımı planlanmıştır. Ajan
gücünü kademeli olarak, her zaman bir üst sınırla birlikte kazanır.

---

## 5. Faz 1 İçin Somut Yapılacaklar Listesi

Bir sonraki kodlama oturumunda sırayla ele alınacak maddeler:

1. [ ] `core/prompts.py` — katmanlı sistem prompt şablonu (persona +
       kurallar + araç kullanım politikası + dinamik araç listesi enjeksiyonu)
2. [ ] `EngineEvent`'e `assistant_delta` ve `task_status` tiplerinin eklenmesi
3. [ ] Adaptörlere streaming desteği (`send_stream()` metodu, adaptör bazlı)
4. [ ] `CoreEngine` içine sonsuz döngü / tekrar tespiti (aynı tool + aynı
       argümanların art arda N kez çağrılmasını engelleme)
5. [ ] Araç argümanı JSON-Schema doğrulama katmanı (`jsonschema` kütüphanesi
       veya minimal elle yazılmış doğrulayıcı)
6. [ ] Hata mesajlarının kullanıcı diline çevrilmesi (ham exception yerine
       "Şu anda X sağlayıcısına ulaşılamıyor, Y'yi deneyebilirsin" gibi)
7. [ ] Çoklu oturum desteği: `CoreEngine` örneklerinin bir `SessionManager`
       üzerinden yönetilmesi
8. [ ] CLI'ye `/new`, `/sessions`, `/tools` komutları
9. [ ] GUI'ye "yazıyor..." göstergesi ve oturum sekmeleri

---

## 6. Açık Kararlar (Tartışılacak)

Kodlamaya başlamadan netleştirilmesi gereken sorular:

- **Hafıza deposu (Faz 2)**: Basit JSON mı, SQLite mı, yoksa baştan
  embedding tabanlı bir vektör deposu mu? (Yerel modellerle embedding
  üretimi ek bir bağımlılık/karmaşıklık getirir.)
- **Planlayıcı (Faz 3)**: Ayrı bir LLM çağrısı ile mi ("önce plan yap"),
  yoksa tek çağrıda "reasoning + plan + execute" birleşik bir prompt
  stratejisiyle mi?
- **Streaming**: Tüm sağlayıcılarda tutarlı davranış garanti edilebilir mi
  (Ollama'nın streaming formatı diğerlerinden farklı) — adaptör başına
  ayrı `send_stream()` mi, yoksa Core'da normalize edilmiş tek bir
  streaming arabirimi mi?
- **Araç onay sistemi (Faz 4)**: Hangi araçlar "tehlikeli" sayılacak ve
  bu sınıflandırma nerede tutulacak (`Tool` dataclass'ına bir
  `requires_confirmation: bool` alanı eklenmesi en olası çözüm)?

---

## 7. Bu Dokümanın Kullanımı

- Her faz başlamadan önce §3'teki ilgili bölüm gözden geçirilir, gerekirse
  güncellenir.
- Her faz bitince §2'deki kabul kriterleri tablosuna karşı kontrol edilir.
- §6'daki açık kararlar, ilgili faz başlamadan netleştirilip buradan
  kaldırılır ve verilen karar §3/§4'e işlenir.
