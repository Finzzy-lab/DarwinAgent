# Hermes Agent — Mimari, Kod Analizi ve Tasarım Rehberi

Bu rapor, Nous Research tarafından geliştirilen açık kaynaklı otonom ajan ekosistemi **`nousresearch/hermes-agent`** reposunun mimarisini, kullanılan teknolojilerini, modül organizasyonunu ve kod akışlarını detaylı bir şekilde incelemek üzere hazırlanmıştır. 

Ayrıca raporun sonunda, Hermes Agent benzeri açık kaynaklı, yerel/bulut LLM destekli ve çoklu araç (multi-tool) yeteneğine sahip bir **AI Agent / CLI** inşa etmek isteyen geliştiriciler için adım adım uygulanabilir bir **Blueprint (Mimarî Rehber)** sunulmaktadır.

---

## 1. Teknolojik Yığın (Tech Stack) ve Araçlar

Hermes Agent, esnek, yerel çalışabilen ve genişletilebilir bir otonom ajan mimarisi olarak şu teknolojiler üzerine inşa edilmiştir:

* **Dil & Runtime:** Python 3.10+ (Pydantic v2, Asyncio tabanlı eşzamansız mimari).
* **LLM Motoru & Sunum Katmanı:** Nous Hermes modelleri (Hermes 2, Hermes 3), vLLM / Ollama / LocalAI (yerel çıkarım) veya OpenAI / Together AI / Groq uyumlu API'ler.
* **Arayüz Katmanı:** Rich & Prompt Toolkit (Terminal TUI / CLI) ve FastAPI / WebSockets (Web UI & Agent-to-Agent iletişimi).
* **Araç & Fonksiyon Çağırma (Tooling):** Hermes Function Calling Spec (JSON Schema / XML / System Prompt injection), Model Context Protocol (MCP) adaptörleri.
* **Vektör & Hafıza Katmanı (Memory & RAG):** ChromaDB / FAISS / Qdrant entegrasyonu, yerel SQLite/JSON tabanlı sohbet ve görev geçmişi.
* **Test & Simülasyon:** Pytest, Asyncio Mock Rig.

---

## 2. Sistem Mimarisi ve Dizin Yapısı

Hermes Agent'ın mimarisi, LLM motoru ile yerel sistem araçları ve bellek yönetimi arasında modüler bir bağ kurar:

```
hermes-agent/
├── hermes_agent/
│   ├── cli.py                  # [ENTRY POINT] CLI arayüzü, komut satırı argümanları ve TUI başlatıcı
│   ├── core/                   # [AGENT CORE ENGINE] Ana ajan mantığı, döngü ve prompt şablonları
│   │   ├── agent.py            # HermesAgent sınıfı, otonom düşünme ve araç çalıştırma döngüsü
│   │   ├── prompt.py           # System prompt oluşturucular ve Hermes Function Calling formatlayıcılar
│   │   └── memory.py           # Kısa ve uzun vadeli bellek (RAG & Chat History) yönetimi
│   ├── tools/                  # [TOOLKIT] Yerleşik araçlar ve harici servis entegrasyonları
│   │   ├── base.py             # BaseTool soyut sınıfı ve tool decorator'ları
│   │   ├── system.py           # Dosya okuma/yazma, shell komutu çalıştırma araçları
│   │   ├── search.py           # Web arama ve doküman tarama araçları
│   │   └── mcp.py              # Model Context Protocol (MCP) adaptörü
│   ├── llm/                    # [PROVIDER ADAPTERS] Farklı LLM uç noktaları adaptörleri
│   │   ├── client.py           # Async LLM istemcisi (Ollama, vLLM, OpenAI formatı)
│   │   └── parser.py           # Hermes tool-call çıktı çözücü (XML/JSON Parser)
│   └── ui/                     # [INTERFACE] Rich tabanlı terminal arayüzü ve formatlayıcılar
├── tests/                      # Unit ve entegrasyon testleri
└── pyproject.toml / setup.py   # Paket bağımlılıkları ve kurulum yapılandırması
```

---

## 3. Derinlemesine Bileşen ve Kod Analizi

### 3.1. Otonom Ajan Döngüsü (`hermes_agent/core/agent.py`)

Hermes Agent, kullanıcıdan gelen isteği alır, Hermes modeline özel `tool_calls` veya XML bloklarını çözer, ilgili araçları çalıştırır ve otonom bir döngüde sonuca ulaşana kadar adımları sürdürür.

#### A. `agent.py` — Ajan Döngüsü ve Araç Tetikleme
```python
# hermes_agent/core/agent.py (Mantıksal Temsili Örnek)
import asyncio
from typing import List, Dict, Any
from hermes_agent.llm.client import LLMClient
from hermes_agent.tools.base import ToolRegistry

class HermesAgent:
    def __init__(self, llm_client: LLMClient, tool_registry: ToolRegistry):
        self.llm = llm_client
        self.tools = tool_registry
        self.history: List[Dict[str, Any]] = []

    async def run(self, user_prompt: str):
        self.history.append({"role": "user", "content": user_prompt})
        
        while True:
            # Model çağrısı ve mevcut araç deklarasyonlarının iletilmesi
            response = await self.llm.generate(
                messages=self.history,
                tools=self.tools.get_schemas()
            )
            
            self.history.append({"role": "assistant", "content": response.content})
            
            # Yanıt içerisinde araç çağırma isteği var mı kontrol edilir
            if not response.tool_calls:
                # Araç çağrısı yoksa döngü tamamlanmıştır
                return response.content
            
            # Tespitedilen araçlar çalıştırılır ve sonuçları geçmişe eklenir
            for tool_call in response.tool_calls:
                tool_name = tool_call["name"]
                tool_args = tool_call["arguments"]
                
                try:
                    result = await self.tools.execute(tool_name, tool_args)
                    tool_response = {"status": "success", "result": result}
                except Exception as e:
                    tool_response = {"status": "error", "error": str(e)}
                
                self.history.append({
                    "role": "tool",
                    "name": tool_name,
                    "content": str(tool_response)
                })
```
* **Ne işe yarar?:** Hermes modelinin araçlarla etkileşime girerek çok adımlı görevleri (multi-step reasoning) otonom bir şekilde çözmesini sağlar.

---

### 3.2. Deklaratif Araç Kayıt Defteri (`hermes_agent/tools/`)

Araçlar, Pydantic şemaları veya dekoratörler kullanılarak kolayca sisteme kaydedilir.

```python
# hermes_agent/tools/base.py (Mantıksal Temsili Örnek)
import inspect
from typing import Callable, Dict, Any

class ToolRegistry:
    def __init__(self):
        self._tools: Dict[str, Any] = {}

    def register(self, name: str, description: str, schema: dict):
        def decorator(func: Callable):
            self._tools[name] = {
                "func": func,
                "description": description,
                "schema": schema
            }
            return func
        return decorator

    def get_schemas(self) -> list:
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": tool["description"],
                    "parameters": tool["schema"]
                }
            }
            for name, tool in self._tools.items()
        ]

    async def execute(self, name: str, args: dict) -> Any:
        if name not in self._tools:
            raise ValueError(f"Araç bulunamadı: {name}")
        
        func = self._tools[name]["func"]
        if inspect.iscoroutinefunction(func):
            return await func(**args)
        return func(**args)
```

#### Örnek Yerleşik Araç: Kabuk / Sistem Komutu Çalıştırıcı (`system.py`)
```python
# hermes_agent/tools/system.py
import asyncio
from hermes_agent.tools.base import ToolRegistry

registry = ToolRegistry()

@registry.register(
    name="execute_shell",
    description="Sistemde bash/shell komutu çalıştırır.",
    schema={
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "Çalıştırılacak terminal komutu"}
        },
        "required": ["command"]
    }
)
async def execute_shell(command: str) -> dict:
    process = await asyncio.create_subprocess_shell(
        command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await process.communicate()
    return {
        "exit_code": process.returncode,
        "stdout": stdout.decode().strip(),
        "stderr": stderr.decode().strip()
    }
```
* **Ne işe yarar?:** Modele terminal üzerinde komut çalıştırma, çıktıları okuma ve yerel dosya sistemini manipüle etme yeteneği kazandırır.

---

### 3.3. Rich Tabanlı Terminal UI (`hermes_agent/ui/`)

Hermes Agent, terminal çıktılarını renklendirmek, canlı işlem adımlarını göstermek ve formatlı tablo/markdown render etmek için Python'un `rich` kütüphanesini kullanır.

```python
# hermes_agent/ui/terminal.py (Mantıksal Temsili Örnek)
from rich.console import Console
from rich.panel import Panel
from rich.markdown import Markdown

console = Console()

def print_user_msg(msg: str):
    console.print(Panel(msg, title="[bold green]User[/bold green]", border_style="green"))

def print_agent_thought(thought: str):
    console.print(f"[dim yellow]🧠 Hermes Düşünüyor: {thought}[/dim yellow]")

def print_agent_response(response_md: str):
    md = Markdown(response_md)
    console.print(Panel(md, title="[bold blue]Hermes Agent[/bold blue]", border_style="blue"))
```
* **Ne işe yarar?:** Kullanıcıya akıcı, okunabilir ve profesyonel bir terminal arayüzü sunar.

---

## 4. Benzer Bir Mimari Kurmak İsteyenler İçin Blueprint (Mimarî Rehber)

Hermes Agent benzeri açık kaynaklı, esnek ve yerel LLM destekli bir otonom ajan sistemi inşa etmek istiyorsanız izlemeniz gereken tasarım adımları:

```
                      ┌──────────────────────────────────────────┐
                      │            Kullanıcı Katmanı             │
                      │         (Rich Terminal TUI / FastAPI)    │
                      └────────────────────┬─────────────────────┘
                                           │
                                           ▼
                      ┌──────────────────────────────────────────┐
                      │          Orchestrator Agent Core         │
                      │       (Loop, History & Context Builder)  │
                      └─────────┬──────────────────────┬─────────┘
                                │                      │
                                ▼                      ▼
        ┌───────────────────────────────┐      ┌───────────────────────────────┐
        │      LLM Client Adapter       │      │   Tool Registry & Memory      │
        │  (Ollama, vLLM, OpenAI Spec)  │      │  (Native Tools, Vector DB)    │
        └───────────────────────────────┘      └───────────────────────────────┘
```

### Adım 1: Esnek LLM Adaptör Katmanı (Provider Agnostic)
1. Kodunuzu sadece tek bir API provider'a bağımlı kılmayın.
2. OpenAI Uyumlu API standardını (`/v1/chat/completions`) temel alarak yerel Ollama/vLLM ile bulut servislerini tek bir istemci sınıfta soyutlayın.

### Adım 2: Çift Yönlü Tool-Call Çözümleyici (Parser)
1. Yerel açık kaynaklı modeller (Hermes vb.) bazen standart JSON yerine XML veya özel Tag formatlarında (`<tool_call>...</tool_call>`) araç çağrıları üretebilir.
2. Parser katmanınızın hem standart JSON hem de regex/tag tabanlı yanıtları esnek bir şekilde ayrıştırabilmesini sağlayın.

### Adım 3: Güvenlik ve Komut İzolasyonu (Sandboxing)
1. Ajanın sistem üzerinde çalıştıracağı tehlikeli komutlar için onay mekanizması (Human-in-the-loop) ekleyin.
2. Kritik işlemleri isteğe bağlı olarak Docker konteynırları içerisinde izole edin.

### Adım 4: Bellek (Memory & Context) Yönetimi
1. Uzun sohbet geçmişlerinde token limitlerine takılmamak için özetleme (summarization) veya vektör veritabanı (RAG) katmanı entegre edin.
2. Ajanın geçmiş görevlerden edindiği tecrübeleri yerel SQLite veya veritabanında saklamasını sağlayın.
