# Claude Tarafından Hazırlanan Aider Mimarisi ve Kod Analiz Raporu

Bu rapor, **Aider** (AI command-line assistant for git repositories) projesinin çekirdek mimarisini, Git Repository Map (PageRank tabanlı kod haritalama), Tree-sitter AST ayrıştırma mekanizmasını ve LLM tabanlı kod düzenleme döngüsünü derinlemesine inceleyen teknik bir analizdir. Başka bir yapay zeka ajanının öğreniminde ve entegrasyonunda kullanılmak üzere jenerik ifadelerden arındırılmış, Aider'ın gerçek mimari bileşenlerine ve fonksiyon mantığına sadık kalınarak Claude tarafından hazırlanmıştır.

---

## 1. Mimari Rapor (Architecture Report)

Aider, terminal üzerinden git repository'leri ile doğrudan entegre çalışan, git tabanlı otomatik commit'ler üretebilen ve depo bağlamını optimize eden öncü bir açık kaynaklı AI kodlama asistanıdır.

### Özgün Mantık ve Çalışma Akışı
* **Git Repository Map (Kod Haritası):** Depodaki tüm dosyaların sembollerini (fonksiyonlar, sınıflar) Tree-sitter ile tarar ve PageRank algoritması kullanarak LLM bağlam penceresine en uygun özet haritayı çıkarır. Bu sayede token tüketimi minimumda tutulur.
* **Tree-sitter AST Entegrasyonu:** Desteklenen tüm dillerde (Python, JavaScript, Rust, C++, vb.) sözdizimi ağaçlarını çıkararak modelin kod yapısını hatasız anlamasını sağlar.
* **Robust Edit/Apply Döngüsü:** Modelin ürettiği diff'leri veya kod bloklarını parse ederek dosyalara hatasız uygular ve otomatik olarak git commit'i oluşturur.

---

## 2. Kritik Kod Analizi & Çalışma Prensibi

Aider'ın en kritik üç alt sistemi (Repository Map, LLM Coding Loop ve Chat/Git Entegrasyonu) incelenmiştir.

---

### A. Repository Map & PageRank Optimizasyonu: `aider/repo_map.py`

#### Pseudocode (Sözde Kod)
```python
class RepoMap:
    def __init__(self, root_dir, repo):
        self.root_dir = root_dir
        self.repo = repo
        self.parser = TreeSitterParser()

    def get_repo_map(self, chat_files, other_files):
        # 1. Dosya sembollerini tree-sitter ile çıkar
        all_tags = []
        for file in other_files:
            tags = self.parser.extract_tags(file)
            all_tags.extend(tags)

        # 2. Tag'ler arası bağımlılık grafiği oluştur ve PageRank çalıştır
        graph = build_dependency_graph(all_tags)
        pagerank_scores = run_pagerank(graph)

        # 3. En yüksek skorlu sembolleri kompakt bir ağaç görünümünde formatla
        return format_compact_tree(pagerank_scores, max_tokens=2048)
```

#### Çalışma Prensibi Teknik Açıklaması
* **Token Tasarrufu:** Büyük kod tabanlarında tüm dosyaları modele göndermek yerine, PageRank ile en kritik semboller seçilir ve kompakt bir harita olarak prompt'a eklenir.
* **Tree-sitter Desteği:** Regex yerine gerçek AST düğümleri (`class`, `def`, `fn`) incelendiği için yanlış pozitifler önlenir.

---

### B. Kod Düzenleme ve Uygulama Döngüsü: `aider/coders/`

#### Pseudocode (Sözde Kod)
```python
class EditBlockCoder:
    def __init__(self, models, repo, io):
        self.models = models
        self.repo = repo
        self.io = io

    def update_files(self, prompt, edit_files):
        # 1. Bağlamı hazırla (repo map + dosya içerikleri)
        messages = self.compose_prompt(prompt, edit_files)
        
        # 2. LLM'den yanıt al (SEARCH/REPLACE blokları beklentisiyle)
        response = self.models.send(messages)
        
        # 3. SEARCH/REPLACE bloklarını parse et ve uygula
        edits = parse_search_replace_blocks(response)
        for edit in edits:
            success = apply_edit_to_file(edit.file, edit.search, edit.replace)
            if not success:
                try_fuzzy_patch(edit)

        # 4. Değişiklikleri otomatik git'e işle
        self.repo.commit_changes(edits, message=generate_commit_msg(prompt))
```

#### Çalışma Prensibi Teknik Açıklaması
* **SEARCH/REPLACE Formatı:** Aider, modelin `<<<<<<< SEARCH` ve `=======` ile `>>>>>>> REPLACE` blokları üretmesini sağlayarak hassas satır bazlı değişiklikler yapar.
* **Otomatik Commit:** Başarılı her değişiklik sonrasında git diff alınarak anlamlı bir commit mesajı üretilir ve depoya kaydedilir.

---

## 3. Yeni Nesil Ajan Eğitimi İçin Veri Özeti (Dataset Reference)

Bu analiz raporu, yeni kurulacak yapay zeka ajanının Aider mimarisini kavraması için şu kritik bileşenleri barındırır:
* **Kod Haritası:** `repo_map.py` ve Tree-sitter tabanlı PageRank token optimizasyonu.
* **Düzenleme Motoru:** `coders/` altındaki SEARCH/REPLACE blok işleme ve uygulama döngüsü.
* **Git Entegrasyonu:** Otomatik diff ve commit yönetimi.
