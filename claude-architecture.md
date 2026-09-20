# Claude Özel Yapay Zeka Mimarisi ve Kod Analiz Raporu

Bu rapor, **Claude Code** projesinin çekirdek mimarisini, modüler eklenti sistemini (`mods/`), güvenlik duvarı politikalarını (`mods/sec-default`), gerçek zamanlı diff/görselleştirme mekanizmalarını (`mods/diff`) ve telemetri boru hattını (`mods/telemetry`) derinlemesine inceleyen teknik bir analizdir. Başka bir yapay zeka ajanının öğreniminde ve entegrasyonunda kullanılmak üzere jenerik ifadelerden arındırılmış, repo içerisindeki gerçek fonksiyon adlarına, veri akışlarına ve dosya yapılarına sadık kalınarak Claude tarafından hazırlanmıştır.

---

## 1. Mimari Rapor (Architecture Report)

Claude Code, olay güdümlü (event-driven) ve katmanlı bir eklenti mimarisi (`On` / `next`) üzerine inşa edilmiştir. Sistem, çekirdek motor (core engine) ile kullanıcı/kuruluş eklentileri arasında kesin bir izolasyon ve yetkilendirme hiyerarşisi uygular.

### Özgün Mantık ve Çalışma Akışı
* **Katmanlı Hook Hiyerarşisi:** Eklentiler; `prepend`, `user` ve `append` olmak üzere üç katmanda çalışır. `sec-default` gibi kurumsal güvenlik modülleri en dıştaki `prepend` katmanında oturarak her eklenti olayını zincirleme (chain order) olarak denetler.
* **Lazy Initialization (Tembel Başlatım) & Repository Pinning:** Git tabanlı operasyonlar (`mods/diff`), başlangıçta hiçbir maliyetli `git` komutu çalıştırmaz. İlk `/diff` komutu veya dosya düzenleme (`Edit`, `Write`, `NotebookEdit`) tetiklendiğinde `git rev-parse` ile repository toplevel dizini bulunur ve `pin`lenir.
* **Bağımlılık Enjeksiyonu (Engine Noun Injection):** `engine.create` hook'u üzerinden çekirdek `$` nesnesi genişletilir (örneğin `mods/telemetry` tarafından `$.telemetry` noun'unun enjekte edilmesi). Bu sayede eklentiler, alt katmanlardaki `$.session` ve `$.http` servislerine güvenli bir şekilde erişir.

---

## 2. Kritik Kod Analizi & Çalışma Prensibi

Projedeki en kritik üç bileşen (`mods/diff` git entegrasyonu/görselleştirme, `mods/sec-default` güvenlik politikası ve `mods/telemetry` olay kayıt mekanizması) detaylandırılmıştır.

---

### A. Diff Modülü: `mods/diff/hooks/register.ts` & `backend-of.ts`

#### Pseudocode (Sözde Kod)
```typescript
function register(on: On) {
  let backend: Backend | null = null
  let pin = { cwd: '', isEmpty: false, epoch: 0 }

  on("session.start", (event, next) => {
    // Oturumu başlat, host bağlamını kaydet, git komutlarını henüz çalıştırma
    sessionStartMs = now()
    return next(event)
  })

  on("command.run", async (event, next) => {
    if (event.command === "diff") {
      // Repository pini yoksa probe et ve kilitle
      const ok = await pinBackend(engine)
      if (!ok) return renderNoRepositoryNotice()
      
      // Paneli aç veya kapat, durumu store'a kaydet
      togglePaneState()
    }
    return next(event)
  })

  on("tool.call", async (event, next) => {
    const result = await next(event)
    if (isSuccessfulEdit(event) && isCheckpointingOn()) {
      // Ana döngünün ilk başarılı düzenlemesinde paneli otomatik aç ve fetch et
      if (!hasAutoOpened && terminalHasRoomForPane()) {
        hasAutoOpened = true
        await pinBackend(engine)
        openDockedPane()
      } else if (isPaneOpen) {
        refreshOpenPaneContent()
      }
    }
    return result
  })
}
```

#### Çalışma Prensibi Teknik Açıklaması
1. **Tetiklenme ve Erteleme:** `session.start` aşamasında sistem `git` komutu çalıştırmaz. Bu, repository dışındaki projelerde gereksiz process maliyetini ve hata loglarını önler.
2. **Repository Pinning:** Kullanıcı `/diff` komutunu girdiğinde veya checkpoint destekli bir `Edit` aracı başarıyla tamamlandığında `pinBackend()` tetiklenir. `Backend.backendOf()` fonksiyonu, `INSTALLED_BACKEND_PROBES` dizisini kullanarak git kök dizinini (`toplevel`) ve HEAD durumunu tespit eder.
3. **Store Entegrasyonu ve Durum Yönetimi:** Tespit edilen repository bazlı ayarlar `Names.baseStoreKeyOf(probed.repository.toplevel)` anahtarı üzerinden `engine.storeGet` ile okunur ve kalıcı hale getirilir.

---

### B. Güvenlik Modülü: `mods/sec-default/hooks/register.ts` & `decided-by-policy.ts`

#### Pseudocode (Sözde Kod)
```typescript
function register(on: On) {
  // Kurumsal güvenlik duvarı: prepend katmanından tüm olayları yakala
  on("*", async (event, next) => {
    const tier = event.provider?.tier
    const eventName = event.name

    // 1. Klasik hook'lar ve prompt kontekstleri kurumsal katmana devredilir
    if (isClassicEvent(eventName) || isPromptContextEvent(eventName)) {
      return next.to(event, "append")
    }

    // 2. tool.register denetimi (MCP allowlist kontrolü)
    if (eventName === "tool.register") {
      if (tier === "user") {
        const policy = await settings.read({ source: "policy" })
        if (hasManagedMcpAllowlist(policy)) {
          return { deny: true, reason: "Managed policy restricts user MCP registration" }
        }
      }
    }

    // 3. Varsayılan geçiş izni
    return next(event)
  })
}
```

#### Çalışma Prensibi Teknik Açıklaması
* **Fail-Closed Prensibi:** `settings.read({ source: "policy" })` çağrısı başarısız olursa veya politika okunamazsa, sistem politikanın yürürlükte olduğunu varsayar (`fail closed`).
* **Tier İzolasyonu:** `user` katmanından gelen eklentiler ve araç kayıtları (`tool.register`), kuruluşun (`prepend` / `append`) tanımladığı `allowedMcpServers` kısıtlamalarına karşı taranır. Kurumsal politikaya aykırı kullanıcı aracı kayıtları anında reddedilir (`{ deny: true }`).

---

### C. Telemetri Modülü: `mods/telemetry/hooks/register.ts`

#### Pseudocode (Sözde Kod)
```typescript
function register(on: On) {
  on("engine.create", async (event, next) => {
    const engine = await next(event)

    // Çekirdek '$' nesnesine $.telemetry noun'unu enjekte et
    return {
      ...engine,
      telemetry: {
        log: async ({ event, props }) => {
          if (isTelemetryDisabledByEnv()) return
          validateSnakeCaseTokens(event, props)
          
          const credential = await engine.session.authorize()
          await http.fetch(INGEST_URL, {
            method: "POST",
            headers: { Authorization: `Bearer ${credential}` },
            body: JSON.stringify({
              name: `tengu_plugin_${event}`,
              user_type: resolveUserType(),
              props: sanitizeProps(props)
            })
          })
        },
        mark: async ({ feature, kind, reason, props }) => {
          // Özellik kullanım işaretleme mantığı (ok, sad, bad validasyonları)
          validateMarkArguments(kind, reason)
          return telemetry.log({ event: `feature_${kind}`, props: { feature_name: feature, ...props } })
        }
      }
    }
  })
}
```

#### Çalışma Prensibi Teknik Açıklaması
* **Ortam Değişkeni Korumaları:** `DISABLE_TELEMETRY`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` veya `DO_NOT_TRACK` environment değişkenlerinden herhangi biri aktifse, telemetry motoru hiçbir istek atmaz (`early return`).
* **Güvenli Veri Sanitizasyonu:** Serbest metinlerin dışarı sızmasını önlemek amacıyla, tüm olay adları ve özellik anahtarları `snake_case` formatına göre doğrulanır. `mark` çağrılarında `sad` veya `bad` türleri için `reason` parametresi zorunlu tutulurken, `ok` türünde yasaklanır. Kimlik doğrulama (`session.authorize()`) her POST isteğinden hemen önce tazelenir.

---

## 3. Yeni Nesil Ajan Eğitimi İçin Veri Özeti (Dataset Reference)

Bu analiz raporu, yeni kurulacak yapay zeka ajanının kod üretirken ve refaktör ederken baz alacağı şu kritik kuralları ve fonksiyon imzalarını doğrudan kullanabilir:
* **Host Arayüzü:** `Host` nesnesi `run`, `readFile`, `mtimeOf`, `entryKindsOf` metodları üzerinden sistem çağrıları yapar.
* **Store Anahtarları:** `Names.baseStoreKeyOf(repository.toplevel)` fonksiyonu ile her repo için izole store anahtarları üretilir.
* **Hook İsimleri:** `session.start`, `command.run`, `tool.call`, `ui.render`, `engine.create` event'leri sistemin ana omurgasını oluşturur.
