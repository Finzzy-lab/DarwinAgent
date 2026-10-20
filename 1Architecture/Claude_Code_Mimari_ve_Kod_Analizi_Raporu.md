# Claude Code — Mimari, Kod Analizi ve Tasarım Rehberi

Bu rapor, Anthropic'in resmi agentic kodlama terminal aracı olan **`claude-code`** (`@anthropic-ai/claude-code`) projesinin mimarisini, kullanılan teknolojilerini, modül organizasyonunu ve kod akışlarını detaylı bir şekilde incelemek üzere hazırlanmıştır. 

Ayrıca raporun sonunda, Claude Code benzeri agentic yeteneklere ve genişletilebilir bir mimariye sahip bir **AI Coding Agent / CLI** inşa etmek isteyen geliştiriciler için aşamalı bir **Blueprint (Mimarî Rehber)** sunulmaktadır.

---

## 1. Teknolojik Yığın (Tech Stack) ve Araçlar

Claude Code, terminal tabanlı yüksek performanslı bir Agentic Kodlama Aracı olarak şu teknolojiler üzerine inşa edilmiştir:

* **Dil & Runtime:** Node.js (v18+) ve TypeScript (Strict mode).
* **Terminal UI (TUI) & Render:** **React 19** + **Ink** (`ink`, `@inkjs/ui`). Terminal ekranı JSX tabanlı bileşenlerle reaktif olarak render edilir.
* **LLM Core Engine:** Anthropic Claude API (`@anthropic-ai/sdk`), Claude 3.5 Sonnet / Claude 3.7 Sonnet modelleri ve doğrudan Function Calling / Tool Use altyapısı.
* **Genişletilebilirlik (Tools & MCP):** **Model Context Protocol (MCP)** client desteği, **LSP (Language Server Protocol)** entegrasyonu ve yerel bash/dosya araçları.
* **Proje Hafızası (Context & Memory):** `CLAUDE.md`, `.claude/settings.json` ve dinamik context toplama katmanı.
* **Build & Bundling:** **esbuild** (Dağıtım için tekil bundle cli.js üretimi).
* **Test & Sandbox Altyapısı:** Vitest / Jest (Unit ve Mock Agent Rig testleri).

---

## 2. Sistem Mimarisi ve Modül Dağılımı

Claude Code'un mimarisi, CLI arayüzünden LLM ile dosya/bash araçları arasındaki çift yönlü Agent döngüsünü yönetecek şekilde modüler tasarlanmıştır:

```
claude-code/
├── src/
│   ├── cli.tsx                 # [ENTRY POINT] CLI başlatma, parametre ayrıştırma ve TUI render
│   ├── core/                   # [AGENT ENGINE] Agent loop, turn orchestration, prompt builder
│   │   ├── agent.ts            # Ana Agent döngüsü ve mesaj yönetimi
│   │   ├── prompt.ts           # System prompt oluşturucu, CLAUDE.md yükleyici
│   │   └── history.ts          # Mesaj ve context geçmişi
│   ├── tools/                  # [TOOL REGISTRY & EXECUTION] Yerleşik araçlar ve MCP
│   │   ├── registry.ts         # Araç kayıt defteri (Tool Registry)
│   │   ├── file/               # Read, Write, Edit (git diff tabanlı ya da string replace) araçları
│   │   ├── bash/               # Güvenli Bash komut çalıştırma aracı
│   │   └── mcp/                # MCP (Model Context Protocol) entegrasyonu
│   ├── lsp/                    # [LANGUAGE SERVER] Kod tamamlama, tanıma gitme, hata denetimi
│   ├── ui/                     # [REACT INK COMPONENTS] Terminal UI bileşenleri
│   │   ├── App.tsx             # Ana TUI konteynırı
│   │   ├── InputPrompt.tsx     # Kullanıcı komut girdisi
│   │   └── ToolExecution.tsx   # Araç çalıştırma ve canlı çıktı (spinner/stream) bileşeni
│   └── utils/                  # [HELPERS] Subprocess yönetimi, git işlemleri, izin denetimi
```

---

## 3. Derinlemesine Bileşen ve Kod Analizi

### 3.1. Agent Döngüsü ve İstem Yönetimi (`src/core/`)

Claude Code'un merkezinde, kullanıcı isteğini alan, bunu sistem yönergeleri (`CLAUDE.md` dahil) ile harmanlayıp Claude API'ye ileten ve model yanıtındaki `tool_use` bloklarını dairesel döngüde çalıştıran motor yer alır.

#### A. `agent.ts` — Ana Agent Döngüsü
Model bir araç tetiklediğinde, bu araç çalıştırılır ve sonucu tekrar modele yanıt olarak dönülür (`tool_result`).

```typescript
// src/core/agent.ts (Mantıksal Temsili Örnek)
import Anthropic from '@anthropic-ai/sdk';
import { ToolRegistry } from '../tools/registry.js';
import { loadProjectMemory } from './prompt.js';

export class ClaudeCodeAgent {
  private anthropic: Anthropic;
  private history: Anthropic.MessageParam[] = [];

  constructor(private toolRegistry: ToolRegistry) {
    this.anthropic = new Anthropic();
  }

  async run(userInput: string, onUpdate: (event: any) => void) {
    const systemPrompt = await loadProjectMemory();
    this.history.push({ role: 'user', content: userInput });

    let keepGoing = true;

    while (keepGoing) {
      const response = await this.anthropic.messages.create({
        model: 'claude-3-7-sonnet-20250219',
        max_tokens: 4096,
        system: systemPrompt,
        messages: this.history,
        tools: this.toolRegistry.getDeclarations(),
      });

      this.history.push({ role: 'assistant', content: response.content });

      // Model yanıtında tool_use bloğu var mı kontrol edilir
      const toolCalls = response.content.filter(block => block.type === 'tool_use');

      if (toolCalls.length === 0) {
        keepGoing = false;
        break;
      }

      // Araçlar çalıştırılır ve tool_result geçmişe eklenir
      for (const toolCall of toolCalls) {
        onUpdate({ type: 'tool_start', tool: toolCall.name, args: toolCall.input });

        const result = await this.toolRegistry.execute(toolCall.name, toolCall.input);

        onUpdate({ type: 'tool_end', tool: toolCall.name, result });

        this.history.push({
          role: 'user',
          content: [
            {
              type: 'tool_result',
              tool_use_id: toolCall.id,
              content: JSON.stringify(result),
            },
          ],
        });
      }
    }
  }
}
```
* **Ne işe yarar?:** Claude modelinin tek bir komutla durmaksızın kod analiz etmesini, düzenlemesini, test çalıştırmasını ve sonuçları değerlendirmesini sağlar (Autonomous Loop).

---

### 3.2. Araç Kayıt ve İzin Katmanı (`src/tools/`)

Claude Code'daki en önemli unsurlardan biri **Güvenlik ve Onay (Permission) Mekanizması**dır.

```typescript
// src/tools/registry.ts (Mantıksal Temsili Örnek)
export interface Tool {
  name: string;
  description: string;
  input_schema: object;
  requiresPermission: boolean;
  execute: (args: any) => Promise<any>;
}

export class ToolRegistry {
  private tools = new Map<string, Tool>();

  register(tool: Tool) {
    this.tools.set(tool.name, tool);
  }

  getDeclarations() {
    return Array.from(this.tools.values()).map(t => ({
      name: t.name,
      description: t.description,
      input_schema: t.input_schema,
    }));
  }

  async execute(name: string, args: any): Promise<any> {
    const tool = this.tools.get(name);
    if (!tool) throw new Error(`Bilinmeyen araç: ${name}`);

    // Güvenlik İlkesi Denetimi
    if (tool.requiresPermission) {
      const approved = await this.askUserApproval(name, args);
      if (!approved) {
        return { status: 'rejected', message: 'Kullanıcı bu komutun çalıştırılmasını reddetti.' };
      }
    }

    return await tool.execute(args);
  }

  private async askUserApproval(name: string, args: any): Promise<boolean> {
    // CLI arayüzüne onay sinyali gönderilir (Y/N promptu)
    return true; 
  }
}
```

#### Örnek Yerleşik Araç: Bash Komut Çalıştırıcı (`bash.ts`)
```typescript
// src/tools/bash.ts
import { exec } from 'child_process';
import { promisify } from 'util';
const execAsync = promisify(exec);

export const BashTool = {
  name: 'Bash',
  description: 'Proje dizininde kabuk komutu çalıştırır.',
  requiresPermission: true,
  input_schema: {
    type: 'object',
    properties: {
      command: { type: 'string', description: 'Çalıştırılacak terminal komutu' }
    },
    required: ['command']
  },
  execute: async ({ command }: { command: string }) => {
    try {
      const { stdout, stderr } = await execAsync(command, { maxBuffer: 1024 * 1024 * 10 });
      return { stdout, stderr, exitCode: 0 };
    } catch (error: any) {
      return { stdout: error.stdout, stderr: error.stderr, exitCode: error.code || 1 };
    }
  }
};
```
* **Ne işe yarar?:** Testlerin (`npm test`), build süreçlerinin (`npm run build`) ve git komutlarının model tarafından doğrudan yürütülmesini sağlar.

---

### 3.3. React Ink Tabanlı Terminal Arayüzü (`src/ui/`)

Claude Code, zengin bir TUI (Terminal User Interface) sunmak üzere React + Ink ekosisteminden faydalanır.

```tsx
// src/ui/App.tsx (Mantıksal Temsili Örnek)
import React, { useState } from 'react';
import { Box, Text, useInput } from 'ink';

export const App: React.FC = () => {
  const [logs, setLogs] = useState<string[]>([]);
  const [input, setInput] = useState('');

  useInput((chars, key) => {
    if (key.return) {
      setLogs(prev => [...prev, `❯ ${input}`]);
      setInput('');
      // Agent döngüsünü tetikle...
    } else if (key.backspace) {
      setInput(prev => prev.slice(0, -1));
    } else {
      setInput(prev => prev + chars);
    }
  });

  return (
    <Box flexDirection="column" padding={1}>
      <Box flexDirection="column" marginBottom={1}>
        {logs.map((log, i) => (
          <Text key={i} color={log.startsWith('❯') ? 'cyan' : 'white'}>
            {log}
          </Text>
        ))}
      </Box>

      <Box>
        <Text color="brightGreen">claude ❯ </Text>
        <Text>{input}</Text>
      </Box>
    </Box>
  );
};
```
* **Ne işe yarar?:** Kod diff'lerinin renklendirilmesini, uzun işlemler sırasında spinner animasyonlarını ve kullanıcı girdi kontrolünü terminal içinde kesintisiz sağlar.

---

## 4. Benzer Bir Mimari Kurmak İsteyenler İçin Blueprint (Mimarî Rehber)

Claude Code yeteneklerinde bir AI Agent CLI mimarisi inşa etmek istiyorsanız takip etmeniz gereken temel tasarım rehberi:

```
                      ┌──────────────────────────────────────────┐
                      │            Kullanıcı Katmanı             │
                      │          (React Ink Terminal TUI)        │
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
        │      Claude API Adapter       │      │   Tool Registry & Sandbox     │
        │   (LLM Calls, Streaming)      │      │ (File, Bash, MCP, LSP, Guard) │
        └───────────────────────────────┘      └───────────────────────────────┘
```

### Adım 1: Context ve Bellek Katmanı (`CLAUDE.md` Benzeri Yapı)
1. Proje kök dizininde `PROJECT.md` veya `.agent/rules.md` gibi dosyaları otomatik okuyan bir modül yazın.
2. Agent her başlatıldığında bu kuralları `System Instruction` olarak LLM'e besleyin. Böylece model projenizin kodlama standartlarını bilir.

### Adım 2: Güvenlik ve İzin Katmanı (Permission Interceptor)
1. Tehlikeli işlemleri (`file write`, `file delete`, `bash execution`) ayırt eden bir onay mekanizması tasarlayın.
2. Kullanıcı onay vermediği sürece araçların çalıştırılmasını engelleyin.

### Adım 3: Olay Tabanlı (Event-Driven) İletişim
1. Core Agent mantığını TUI arayüzünden tamamen ayırın.
2. `EventEmitter` kullanarak `tool_start`, `tool_result`, `chunk`, `approval_required` gibi olaylar (events) fırlatın. TUI katmanı sadece bu olayları dinleyip terminal bileşenlerini render etmelidir.

### Adım 4: MCP ve LSP Entegrasyonu
1. Dış dünya entegrasyonu için Model Context Protocol (MCP) client altyapısı ekleyin.
2. Kod düzenleme hassasiyetini artırmak için Language Server Protocol (LSP) bağlayıcıları ile sentaks hatalarını düzenleme anında tespit edin.
