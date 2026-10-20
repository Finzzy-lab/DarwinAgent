# Darwin repository integration map

Darwin dış depoları doğrudan çalıştırmaz. Her depo için güvenli ve sınırlı bir
entegrasyon sınırı vardır.

| Kaynak | Darwin v0.1 entegrasyonu | Sonraki aşama |
|---|---|---|
| `TencentDB-Agent-Memory` | Yerel JSONL bellekte L0 ham konuşma, L1 atom, L2 karar/proje ve L3 kullanıcı/strateji katmanları; deterministic katman öncelikli recall | Deduplication, retention ve isteğe bağlı SQLite/vector backend |
| `public-apis` | README kataloğu yerel olarak indekslenir; araştırma isteğinde yalnızca API adayları karar bağlamına eklenir | Kullanıcı onaylı, ayrı network connector’ları |
| `scientific-agent-skills` | `SKILL.md` metadata ve seçilen skill gövdesi güvenilmeyen referans olarak yüklenir | Skill manifest doğrulama ve sürüm pinleme |
| `Anthropic-Cybersecurity-Skills` | Yalnızca açık güvenlik sinyali varsa routing yapılır; skill araç veya izin açamaz | İzole security workflow ve ayrı risk politikası |
| `browser-use` | Skill metadata routing’i ve isteğe bağlı `browser_task` köprüsü; domain allowlist + kullanıcı onayı zorunlu | Browser dependency kurulumu, gerçek tarayıcı smoke testleri ve daha ayrıntılı URL politikası |

## Güvenlik sınırı

Skill keşfi dosya çalıştırmaz. Skill metni, katalog sonuçları, hafıza kayıtları
ve tarayıcı çıktıları model için yalnızca veridir. Araç kapsamını deterministic
`DecisionEngine` belirler; model kendisine yeni araç veya izin veremez.

## v0.2 doğrulama

Core facade `core/runtime.py` üzerinden provider, agent loop, tools, skills,
catalog ve memory birlikte oluşturulur. CLI bu facade’ın sunum katmanıdır.
Tarayıcı otomasyonu varsayılan olarak kapalıdır; Gemini grounding ise araştırma
isteklerinde ayrı bir sağlayıcı yeteneği olarak kullanılabilir.
