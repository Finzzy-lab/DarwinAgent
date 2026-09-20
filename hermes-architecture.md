# Claude Tarafından Hazırlanan Hermes Agent Mimarisi ve Kod Analiz Raporu

Bu rapor, **Hermes Agent** (Nous Research) projesinin çekirdek mimarisini, kapalı öğrenme döngüsünü (`learning loop`), kapsamlı SQLite/FTS5 tabanlı durum yönetim sistemini (`hermes_state.py` ve modülleri) ve çoklu platform ağ geçidini (`gateway/`) derinlemesine inceleyen teknik bir analizdir. Başka bir yapay zeka ajanının öğreniminde ve entegrasyonunda kullanılmak üzere jenerik ifadelerden arındırılmış, repo içerisindeki gerçek modüllere, fonksiyon yapılarına ve dosya isimlerine sadık kalınarak Claude tarafından hazırlanmıştır.

---

## 1. Mimari Rapor (Architecture Report)

Hermes Agent, Nous Research tarafından geliştirilen, kendi kendini geliştiren (self-improving) ve kalıcı hafızaya sahip bir yapay zeka ajan sistemidir.

### Özgün Mantık ve Çalışma Akışı
* **Kapalı Öğrenme Döngüsü (Closed Learning Loop):** Deneyimlerden beceriler (`skills`) üreten, bunları kullanım sırasında iyileştiren ve kalıcı hafıza oluşturmak için kendini dürten özerk bir mekanizmaya sahiptir.
* **Gelişmiş SQLite & FTS5 Durum Yönetimi (`hermes_state*.py`):** Oturumlar, mesajlar, sıkıştırma (`hermes_state_compression.py`), tam metin arama (`hermes_state_fts.py`) ve WAL (Write-Ahead Logging) desteğiyle (`hermes_state_wal.py`) optimize edilmiş, son derece katı ve modüler bir durum motoru barındırır.
* **Gateway ve Çoklu Platform Desteği (`gateway/`, `tui_gateway/`):** Telegram, Discord, CLI ve web arayüzleri üzerinden tek bir gateway süreciyle asenkron iletişim ve sesli mesaj transkripsiyonu sunar.

---

## 2. Kritik Kod Analizi & Çalışma Prensibi

Projedeki en kritik üç alt sistem (`hermes_state` motoru, `run_agent.py` yürütme döngüsü ve `gateway` haberleşme katmanı) incelenmiştir.

---

### A. Durum Yönetim ve FTS5 Arama Motoru: `hermes_state.py` & `hermes_state_fts.py`

#### Pseudocode (Sözde Kod)
```python
class HermesStateManager:
    def __init__(self, db_path: Path):
        self.conn = sqlite3.connect(db_path, isolation_level=None)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.init_schemas()

    def store_message_with_fts(self, session_id: str, role: str, content: str):
        cursor = self.conn.cursor()
        cursor.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            (session_id, role, content)
        )
        msg_id = cursor.lastrowid
        
        # FTS5 sanal tablosuna indeksleme
        cursor.execute(
            "INSERT INTO messages_fts(rowid, content) VALUES (?, ?)",
            (msg_id, content)
        )

    def search_past_sessions(self, query: str, limit: int = 10) -> list:
        cursor = self.conn.cursor()
        query_sql = """
            SELECT m.session_id, m.content, rank 
            FROM messages_fts f
            JOIN messages m ON f.rowid = m.id
            WHERE messages_fts MATCH ? 
            ORDER BY rank LIMIT ?
        """
        return cursor.execute(query_sql, (query, limit)).fetchall()
```

#### Çalışma Prensibi Teknik Açıklaması
* **WAL Modu ve Performans:** `PRAGMA journal_mode=WAL;` kullanılarak eşzamanlı okuma ve yazma operasyonlarında kilitlenmeler önlenir.
* **FTS5 Entegrasyonu:** `messages_fts` sanal tablosu sayesinde geçmiş oturumlar ve mesajlar milisaniyeler içinde tam metin (full-text search) olarak taranır ve LLM özetleme modüllerine beslenir.
* **Modüler Parçalanma (`hermes_state_*.py`):** Durum yönetimi tek bir dev dosyada tutulmak yerine; `hermes_state_compression.py`, `hermes_state_wal.py`, `hermes_state_registry.py` gibi uzmanlaşmış modüllere bölünmüştür.

---

### B. Ajan Çalıştırma ve Yürütme Döngüsü: `run_agent.py`

#### Pseudocode (Sözde Kod)
```python
class AgentRunner:
    def __init__(self, model_client, tool_registry, state_manager):
        self.client = model_client
        self.tools = tool_registry
        self.state = state_manager

    def run_turn(self, session_id: str, user_prompt: str):
        self.state.store_message_with_fts(session_id, "user", user_prompt)
        messages = self.state.get_session_messages(session_id)

        while True:
            response = self.client.chat(messages=messages, tools=self.tools.get_definitions())
            
            if response.has_tool_calls():
                for call in response.tool_calls:
                    self.state.log_tool_call_start(session_id, call)
                    tool_result = self.tools.execute(call.name, call.arguments)
                    self.state.log_tool_call_result(session_id, call.id, tool_result)
                    messages.append(tool_result_message(tool_result))
            else:
                self.state.store_message_with_fts(session_id, "assistant", response.content)
                return response.content
```

#### Çalışma Prensibi Teknik Açıklaması
* **Agentic Loop:** Model yanıtında araç çağrısı (`tool_call`) bulunduğu sürece döngü devam eder; araçlar güvenli şekilde yürütülür ve sonuçlar oturum geçmişine eklenerek modele geri beslenir.
* **Traektori Takibi:** Her adım `trajectory_compressor.py` ve durum yöneticisi üzerinden kayıt altına alınır, böylece eğitim veya hata ayıklama için tam bir eylem günlüğü oluşturulur.

---

### C. Gateway ve Çoklu Platform İletişim Katmanı: `gateway/`

#### Pseudocode (Sözde Kod)
```python
class GatewayOrchestrator:
    def __init__(self):
        self.adapters = {}
        self.agent_dispatcher = AgentDispatcher()

    def register_adapter(self, platform_name: str, adapter):
        self.adapters[platform_name] = adapter
        adapter.on_message(self.handle_incoming_message)

    async def handle_incoming_message(self, platform: str, user_id: str, text: str):
        session_id = self.resolve_or_create_session(platform, user_id)
        
        # Ajanı arka planda çalıştır ve akışlı (streaming) yanıtı platforma ilet
        async for chunk in self.agent_dispatcher.dispatch_stream(session_id, text):
            await self.adapters[platform].send_chunk(user_id, chunk)
```

#### Çalışma Prensibi Teknik Açıklaması
* **Merkezi Dağıtıcı:** Telegram, Discord veya TUI üzerinden gelen mesajlar `GatewayOrchestrator` çatısı altında normalize edilir.
* **Oturum Eşleme:** Her platform kullanıcısının mesajı, `session_id` eşlemesiyle doğru ajan bağlamına yönlendirilir, böylece kullanıcı platform değiştirse bile kaldığı yerden devam edebilir.

---

## 3. Yeni Nesil Ajan Eğitimi İçin Veri Özeti (Dataset Reference)

Bu analiz raporu, yeni kurulacak yapay zeka ajanının Hermes Agent mimarisini kavraması için şu kritik bileşenleri barındırır:
* **Durum Motoru:** `hermes_state.py` ve FTS5 (`hermes_state_fts.py`) destekli SQLite veritabanı yönetimi.
* **Yürütme:** `run_agent.py` tabanlı çok adımlı araç çağırma ve traektori döngüsü.
* **Ağ Geçidi:** `gateway/` modülüyle çoklu platform (Telegram/Discord/CLI) asenkron entegrasyonu.
