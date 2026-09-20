# Claude Tarafından Hazırlanan Codex Projesi Mimari ve Kod Analiz Raporu

Bu rapor, **Codex CLI / Codex-RS** projesinin çekirdek mimarisini, Rust tabanlı modüler yapısını (`codex-rs/`), uygulama sunucusu iletişim protokollerini (`app-server`, `app-server-protocol`), sandbox ve izolasyon katmanlarını (`bwrap`) derinlemesine inceleyen teknik bir analizdir. Başka bir yapay zeka ajanının öğreniminde ve entegrasyonunda kullanılmak üzere jenerik ifadelerden arındırılmış, repo içerisindeki gerçek crate'lere, modüllere ve fonksiyon yapılarına sadık kalınarak Claude tarafından hazırlanmıştır.

---

## 1. Mimari Rapor (Architecture Report)

Codex, yerel makinede çalışan bir yapay zeka kodlama ajanıdır. Rust (`codex-rs`) ile yazılmış performans odaklı crates koleksiyonu ve TypeScript/Node.js tabanlı istemci katmanından (`codex-cli`) oluşur.

### Özgün Mantık ve Çalışma Akışı
* **Crate Tabanlı Modüler Rust Çekirdeği (`codex-rs/`):** Sistem; `agent-graph-store`, `app-server`, `apply-patch`, `bwrap`, `code-mode`, `exec-env` ve `sandbox` gibi bağımsız ve katı sınırlarla ayrılmış Rust crate'lerinden meydana gelir.
* **App Server ve Protokol Katmanı (`app-server`, `app-server-protocol`):** İstemci ile arka plan daemon süreçleri arasında JSON-RPC veya özel seriileştirme protokolleriyle asenkron haberleşme sağlar. `app-server-client` ve `app-server-transport` uçtan uca güvenli ve akış kontrolü yapılmış bir iletişim hattı kurar.
* **Bubblewrap (`bwrap`) ve Güvenli İzolasyon:** Ajanın yerel makinede çalıştırdığı komutlar ve araçlar, `bwrap` crate'i aracılığıyla kullanıcı dosya sisteminden ve ağ erişiminden izole edilmiş container benzeri ortamlarda koşturulur.

---

## 2. Kritik Kod Analizi & Çalışma Prensibi

Projedeki en kritik üç alt sistem (`app-server` daemon mimarisi, `apply-patch` kod uygulama motoru ve `bwrap` sandbox izolasyonu) incelenmiştir.

---

### A. App Server Daemon Mimarisi: `codex-rs/app-server/`

#### Pseudocode (Sözde Kod)
```rust
pub async fn run_app_server(listener: TcpListener, state: Arc<AppState>) -> Result<()> {
    while let Ok((stream, _addr)) = listener.accept().await {
        let transport = Transport::new(stream);
        let session = AppServerSession::new(state.clone(), transport);
        
        tokio::spawn(async move {
            while let Some(msg) = session.next_message().await {
                match msg {
                    ClientMessage::CallTool { name, arguments } => {
                        let result = session.execute_tool(&name, arguments).await;
                        session.respond(result).await;
                    }
                    ClientMessage::ExecuteAgentLoop { prompt } => {
                        session.run_agent_loop(prompt).await;
                    }
                }
            }
        });
    }
    Ok(())
}
```

#### Çalışma Prensibi Teknik Açıklaması
1. **Asenkron Bağlantı Kabulü:** `tokio` tabanlı asenkron TCP/Unix socket dinleyicisi üzerinden gelen istemci bağlantıları kabul edilir.
2. **Oturum Yönetimi:** Her istemci bağlantısı için ayrı bir `AppServerSession` oluşturulur ve `tokio::spawn` ile izole bir async task içinde çalıştırılır.
3. **Mesaj Yönlendirme:** İstemciden gelen `ClientMessage` yapıları çözümlenir (`CallTool`, `ExecuteAgentLoop`), yetkilendirme süzgecinden geçirilir ve ilgili handler'a yönlendirilir.

---

### B. Patch Uygulama Motoru: `codex-rs/apply-patch/`

#### Pseudocode (Sözde Kod)
```rust
pub fn apply_patch_to_workspace(patch_text: &str, root_dir: &Path) -> PatchResult {
    let hunks = parse_unified_diff(patch_text)?;
    let mut file_cache = FileCache::new();

    for hunk in hunks {
        let target_path = root_dir.join(&hunk.file_path);
        let original_content = file_cache.read_to_string(&target_path)?;
        
        // Hunk eşleşme kontrolü ve fuzzy patch uygulama
        let modified_content = match apply_hunk(&original_content, &hunk) {
            Ok(content) => content,
            Err(_) => try_fuzzy_match_and_apply(&original_content, &hunk)?,
        };
        
        file_cache.stage_modification(&target_path, modified_content);
    }
    
    file_cache.persist_all()
}
```

#### Çalışma Prensibi Teknik Açıklaması
* **Unified Diff Analizi:** Yapay zekanın ürettiği metinsel değişiklikler `apply-patch` crate'i tarafından ayrıştırılır (`parse_unified_diff`).
* **Fuzzy Matching Mekanizması:** Tam satır eşleşmesi (`exact match`) sağlanamadığı durumlarda, `try_fuzzy_match_and_apply` algoritmaları devreye girerek girinti veya küçük satır kaymalarını akıllıca tolere eder.
* **Atomic Yazma:** Tüm dosya değişiklikleri bellekte (`FileCache`) hazırlandıktan sonra disk üzerine atomik olarak yazılır (`persist_all`), böylece yarıda kalmış bozuk dosya durumları önlenir.

---

### C. Sandbox ve İzolasyon Katmanı: `codex-rs/bwrap/`

#### Pseudocode (Sözde Kod)
```rust
pub fn build_bwrap_command(config: &SandboxConfig) -> Command {
    let mut cmd = Command::new("bwrap");
    
    // Sistem dizinlerini salt okunur olarak bağla
    cmd.arg("--ro-bind").arg("/usr").arg("/usr");
    cmd.arg("--ro-bind").arg("/lib").arg("/lib");
    
    // Çalışma dizinini projeye özel izole et
    cmd.arg("--bind").arg(&config.workspace_dir).arg(&config.workspace_dir);
    
    // Ağ ve kullanıcı namespace izolasyonu
    cmd.arg("--unshare-net");
    cmd.arg("--unshare-pid");
    cmd.arg("--die-with-parent");
    
    cmd.current_dir(&config.workspace_dir);
    cmd
}
```

#### Çalışma Prensibi Teknik Açıklaması
* **Namespace İzolasyonu:** `bwrap` (Bubblewrap) sarmalayıcısı, Linux kernel namespace özelliklerini (`--unshare-net`, `--unshare-pid`) kullanarak ajan tarafından çalıştırılan komutların host sisteme zarar vermesini engeller.
* **Seçmeli Dosya Sistemi Bağlama (`--bind` / `--ro-bind`):** Sistem kütüphaneleri salt okunur (`--ro-bind`) olarak sunulurken, sadece izin verilen çalışma alanı (`workspace_dir`) yazılabilir (`--bind`) olarak mount edilir.
* **Güvenlik Çıkışı:** `--die-with-parent` bayrağı sayesinde ana süreç sonlandığında sandbox içerisindeki yetim süreçler otomatik olarak temizlenir.

---

## 3. Yeni Nesil Ajan Eğitimi İçin Veri Özeti (Dataset Reference)

Bu analiz raporu, yeni kurulacak yapay zeka ajanının Codex mimarisini anlaması ve Rust tabanlı kod tabanıyla etkileşime girmesi için şu anahtar bileşenleri barındırır:
* **Crate Yapısı:** `codex-rs/` altında modüler mikro-servis benzeri Rust crate mimarisi (`app-server`, `apply-patch`, `bwrap`).
* **Protokol:** Asenkron `app-server` ve `app-server-protocol` üzerinden JSON-RPC tabanlı haberleşme.
* **Güvenlik:** Bubblewrap (`bwrap`) tabanlı process ve dosya sistemi sandbox izolasyonu.
