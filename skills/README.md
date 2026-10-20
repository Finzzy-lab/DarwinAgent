# Darwin Skill Packs

Darwin skill dizinlerini `DARWIN_SKILL_PATHS` ile alır. Varsayılan geliştirme
yolları, çalışma alanındaki scientific-agent-skills ve
Anthropic-Cybersecurity-Skills ve browser-use depolarının `skills/`
klasörleridir.

Registry ilk aşamada yalnızca `SKILL.md` frontmatter bilgisini okur. Skill
gövdesi yalnızca karar mekanizması seçtiğinde yüklenir; script ve bağımlılıklar
otomatik çalıştırılmaz.

Güvenlik skill’leri yalnızca istekte açıkça güvenlik/siber tehdit konusu varsa
seçilir. Browser skill’leri de yalnızca tarayıcı/web görevi sinyali varsa
seçilir. Skill içeriği güvenilmeyen referans metni olarak modele verilir; hiçbir
skill kendi başına araç veya izin açamaz.

Örnek:

```bash
export DARWIN_SKILL_PATHS="/path/to/scientific/skills:/path/to/security/skills"
```
