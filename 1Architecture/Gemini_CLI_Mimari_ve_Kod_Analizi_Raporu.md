# Gemini CLI — Mimari, Kod Analizi ve Tasarım Rehberi

Bu rapor, **`google-gemini/gemini-cli`** reposunun tüm mimarisini, kullanılan teknolojileri, klasör/modül organizasyonunu ve kritik kod akışlarını kapsamlı bir şekilde incelemek üzere hazırlanmıştır. 

Ayrıca raporun sonunda, benzer ölçekte ve yetenekte modern bir **AI Agent / CLI** mimarisi kurmak isteyen yazılımcılar için adım adım uygulanabilir bir **Blueprint (Mimarî Rehber)** sunulmaktadır.

---

## 1. Teknolojik Yığın (Tech Stack) ve Araçlar

Proje, modern TypeScript ekosisteminin en olgun araçları bir araya getirilerek kurgulanmıştır:

* **Dil & Runtime:** Node.js (v18+) ve TypeScript (Strict mode).
* **Monorepo Yönetimi:** **npm workspaces** (veya `pnpm` / `lerna` benzeri katmanlar). Paketler arası bağımlılıklar ve dev-server süreçleri tek noktadan yönetilir.
* **Terminal UI (TUI):** **React 19** + **Ink** (`ink`, `ink-text-input`, `ink-select-input`). Terminal ekranı DOM benzeri JSX bileşenleriyle reaktif olarak render edilir.
* **LLM Engine:** `@google/genai` (Official Google GenAI SDK) ve Gemini 1.5 Pro / Flash modelleri.
* **Extensibility / Tooling:** **Model Context Protocol (MCP)** client/server mimarisi ve deklaratif JSON-Schema tabanlı Function Calling.
* **Build & Bundling:** **esbuild** (Hızlı bundle işlemleri ve standalone binary çıktısı için), **TSUP** veya **swc**.
* **Test Altyapısı:** Vitest / Jest (Unit ve Mock Rig testleri için).

---

## 2. Monorepo Paket Yapısı ve Sorumluluk Dağılımı

Monorepo mimarisi, kodun yeniden kullanılabilirliğini ve modülerliğini üst seviyeye çıkarır:

```
gemini-cli/
├── packages/
│   ├── core/                  # [ÇEKİRDEK MOTOR] LLM iletişimi, Tool Registry, MCP Client, Policy Engine
│   ├── cli/                   # [TUI / INTERACTION] Ink tabanlı React bileşenleri, Klavye/Fare dinleyicileri
│   ├── sdk/                   # [PROGRAMATİK KULLANIM] Harici Node.js projelerinin projeyi kütüphane olarak eklemesi için
│   ├── devtools/              # [MOCK & DEV SERVER] Geliştirme anında LLM yanıtlarını simüle eden Web/UI arayüzü
│   ├── a2a-server/            # [AGENT-TO-AGENT] Ajanların birbiriyle haberleşmesini sağlayan sunucu katmanı
│   ├── vscode-ide-companion/  # [IDE ENTEGRASYONU] VS Code extension bağlayıcısı
│   └── test-utils/            # Test ortamları için Mock LLM Rig'leri ve Test Fixture'ları
├── integration-tests/         # Sandbox, Docker ve OS seviyesindeki entegrasyon testleri
└── bundle/                    # Dağıtıma hazır tekil JS (Executable) çıktı dizini
```

---

## 3. Derinlemesine Bileşen ve Kod Analizi

### 3.1. Çekirdek Sohbet ve Oturum Yönetimi (`packages/core/src/core/`)

Sistemin kalbi, LLM ile bağlantı kuran, sohbet geçmişini koruyan ve modelden gelen `FunctionCall` taleplerini yönlendiren katmandır.

#### A. `geminiChat.ts` — SDK Sarmalayıcısı ve Retry Mekanizması
Doğrudan SDK çağırmak yerine, ağ hataları, hız limitleri (rate limit) ve SDK içi durum yönetimlerini (state management) sarmalayan `GeminiChat` sınıfı kullanılır.

```typescript
// packages/core/src/core/geminiChat.ts (Mantıksal Temsili Örnek)
import { GoogleGenAI, GenerateContentParameters } from '@google/genai';
import { AgentChatHistory } from './history.js';
import { retryWithBackoff } from '../utils/retry.js';

export class GeminiChat {
  private history: AgentChatHistory;

  constructor(
    private readonly client: GoogleGenAI,
    private readonly modelName: string,
    systemInstruction?: string
  ) {
    this.history = new AgentChatHistory(systemInstruction);
  }

  async sendMessage(params: GenerateContentParameters) {
    // Sohbet geçmişini ve mevcut parametreleri birleştirir
    const fullContent = this.history.buildPayload(params.contents);

    // Üstsel geri çekilme (exponential backoff) ile dayanıklı istek
    const response = await retryWithBackoff(async () => {
      return await this.client.models.generateContent({
        model: this.modelName,
        contents: fullContent,
        config: params.config,
      });
    }, { maxRetries: 3, initialDelayMs: 1000 });

    // Modeli yanıtını geçmişe ekler
    this.history.appendTurn('model', response.candidates[0].content);
    return response;
  }
}
```
* **Ne işe yarar?:** Kesintisiz bir agent deneyimi sağlar. Bağlantı koptuğunda veya model sınırlarına ulaşıldığında otomatik yeniden dener.

---

#### B. `turn.ts` — Etkileşim Turu ve Düşünce (Thought) Çözümleyici
Gemini modelleri yanıt üretirken mantıksal düşünce aşamalarını (`<thought>...</thought>` veya belirli meta bloklar) ve araç çağırma isteklerini bir arada gönderir. `Turn` sınıfı bu çıktıyı ayrıştırır.

```typescript
// packages/core/src/core/turn.ts (Mantıksal Temsili Örnek)
export interface ThoughtSummary {
  reasoning: string;
  hasToolCalls: boolean;
}

export class Turn {
  constructor(public readonly rawResponseText: string) {}

  /**
   * Modelin ürettiği metin içerisinden düşünce adımlarını ayıklar.
   */
  public parseThought(): ThoughtSummary {
    const thoughtRegex = /<thought>([\s\S]*?)<\/thought>/i;
    const match = this.rawResponseText.match(thoughtRegex);

    return {
      reasoning: match ? match[1].trim() : '',
      hasToolCalls: this.rawResponseText.includes('tool_use'),
    };
  }

  public getCleanText(): string {
    return this.rawResponseText.replace(/<thought>[\s\S]*?<\/thought>/gi, '').trim();
  }
}
```
* **Ne işe yarar?:** Kullanıcıya arka planda dönen karmaşık mantığı (Chain-of-Thought) temiz bir arayüz bileşeni olarak gösterebilmeyi sağlar.

---

### 3.2. Dinamik Araç ve MCP Yönetimi (`packages/core/src/tools/`)

Gemini CLI, sisteme yetenek eklemeyi son derece esnek tutmuştur. Hem yerel fonksiyonlar hem de harici MCP sunucuları tek bir havuzda birleşir.

```typescript
// packages/core/src/tools/tool-registry.ts (Mantıksal Temsili Örnek)
import { FunctionDeclaration } from '@google/genai';

export interface ExecutableTool {
  name: string;
  declaration: FunctionDeclaration;
  execute: (args: Record<string, any>) => Promise<any>;
}

export class ToolRegistry {
  private tools = new Map<string, ExecutableTool>();

  public register(tool: ExecutableTool): void {
    if (this.tools.has(tool.name)) {
      console.warn(`[ToolRegistry] ${tool.name} zaten kayıtlı, üzerine yazılıyor.`);
    }
    this.tools.set(tool.name, tool);
  }

  // LLM'e gönderilmek üzere JSON Schema deklerasyonlarını toplar
  public getDeclarations(): FunctionDeclaration[] {
    return Array.from(this.tools.values()).map(t => t.declaration);
  }

  // LLM bir araç tetiklediğinde çağrılır
  public async executeTool(name: string, args: Record<string, any>): Promise<any> {
    const tool = this.tools.get(name);
    if (!tool) throw new Error(`Araç bulunamadı: ${name}`);
    
    try {
      return await tool.execute(args);
    } catch (error) {
      return { error: (error as Error).message };
    }
  }
}
```

#### Örnek Yerleşik Araç: Dosya Okuma (`read-file.ts`)
```typescript
// packages/core/src/tools/read-file.ts
import * as fs from 'fs/promises';
import { ExecutableTool } from './tool-registry.js';

export const ReadFileTool: ExecutableTool = {
  name: 'read_file',
  declaration: {
    name: 'read_file',
    description: 'Verilen dosya yolundaki içeriği okur.',
    parameters: {
      type: 'OBJECT',
      properties: {
        filePath: { type: 'STRING', description: 'Okunacak dosyanın tam veya göreceli yolu' }
      },
      required: ['filePath']
    }
  },
  execute: async ({ filePath }: { filePath: string }) => {
    const content = await fs.readFile(filePath, 'utf-8');
    return { content };
  }
};
```
* **Ne işe yarar?:** LLM'e kendi başına yapamayacağı disk işlemleri, kabuk komutları çalıştırma (`shell`), web araması yapma yeteneklerini güvenli bir şema üzerinden kazandırır.

---

### 3.3. Interactive CLI & React Ink Arayüzü (`packages/cli/src/`)

Geleneksel `readline` tabanlı terminal uygulamalarının aksine, proje **React + Ink** kullanır. Bu sayede terminalde React bileşen hiyerarşisi (`useState`, `useEffect`, `Context API`) çalışır.

```tsx
// packages/cli/src/interactiveCli.tsx (Mantıksal Temsili Örnek)
import React, { useState, useEffect } from 'react';
import { Box, Text, useInput } from 'ink';
import { GeminiChat } from '@google/gemini-cli-core';

export const InteractiveCli: React.FC<{ chatInstance: GeminiChat }> = ({ chatInstance }) => {
  const [messages, setMessages] = useState<Array<{ role: string; text: string }>>([]);
  const [input, setInput] = useState('');
  const [isThinking, setIsThinking] = useState(false);

  // Klavye olaylarını dinleme (Enter, Ctrl+C vb.)
  useInput((inputChar, key) => {
    if (key.return) {
      handleSend();
    } else if (key.backspace || key.delete) {
      setInput(prev => prev.slice(0, -1));
    } else {
      setInput(prev => prev + inputChar);
    }
  });

  const handleSend = async () => {
    if (!input.trim()) return;
    
    const userMsg = input;
    setInput('');
    setMessages(prev => [...prev, { role: 'user', text: userMsg }]);
    setIsThinking(true);

    const response = await chatInstance.sendMessage({ contents: userMsg });
    setIsThinking(false);
    setMessages(prev => [...prev, { role: 'model', text: response.text }]);
  };

  return (
    <Box flexDirection="column" padding={1}>
      {/* Mesaj Geçmişi Render Alanı */}
      {messages.map((m, idx) => (
        <Box key={idx} marginBottom={1}>
          <Text color={m.role === 'user' ? 'green' : 'blue'}>
            {m.role === 'user' ? '❯ ' : 'Gemini: '}
          </Text>
          <Text>{m.text}</Text>
        </Box>
      ))}

      {/* Yükleniyor Durumu */}
      {isThinking && <Text color="yellow">Gemini düşünüyor ve araçları çalıştırıyor...</Text>}

      {/* Input Alanı */}
      <Box marginTop={1}>
        <Text color="cyan">Prompt: </Text>
        <Text>{input}</Text>
      </Box>
    </Box>
  );
};
```
* **Ne işe yarar?:** Terminali tıpkı bir web uygulaması gibi dinamik tutar; kaydırma (scrolling), tuş kombinasyonları (Vim modları), renkli çıktılar ve canlı loader animasyonları sunar.

---

## 4. Benzer Bir Mimari Kurmak İsteyenler İçin Blueprint (Mimarî Rehber)

Bu mimariyi temel alarak kendi AI Agent projenizi (örneğin: özel bir DevOps agent'ı veya kod inceleme asistanı) inşa etmek istiyorsanız, izlemeniz gereken tasarım adımları şunlardır:

```
                  ┌──────────────────────────────────────────┐
                  │          Kullanıcı Katmanı               │
                  │   (CLI React-Ink / VSCode / Web UI)     │
                  └────────────────────┬─────────────────────┘
                                       │
                                       ▼
                  ┌──────────────────────────────────────────┐
                  │            Core Agent Core               │
                  │       (Turn Engine & Orchestrator)       │
                  └─────────┬──────────────────────┬─────────┘
                            │                      │
                            ▼                      ▼
    ┌───────────────────────────────┐      ┌───────────────────────────────┐
    │     LLM Adapter Layer         │      │     Tool & Policy Registry    │
    │ (Retry, History, Prompt Templ)│      │  (Native Tools + MCP Client)  │
    └───────────────────────────────┘      └───────────────────────────────┘
```

### Adım 1: Monorepo ve Workspace Kurulumu
1. `npm workspaces` veya `pnpm-workspace.yaml` ile projeyi paketlere ayırın:
   * `@my-agent/core`: Sadece saf TypeScript. Node.js dışı bağımlılıklara minimum seviyede ihtiyaç duymalıdır.
   * `@my-agent/cli`: React & Ink bağımlılıklarının toplandığı sunum katmanı.
2. İş mantığını asla CLI içine yazmayın. CLI sadece `core` paketi tarafından verilen `Observable` veya `EventEmitter` olaylarını dinleyip ekrana basmalıdır.

### Adım 2: Deklaratif Tool Registry ve Güvenlik Sınırları (Policy)
1. Araçlarınızı (Tools) yazarken JSON-Schema kullanın.
2. Araçları çalıştırmadan önce bir **Policy/Approval (Onay)** katmanı koyun. 
   * *Örnek:* LLM bir `shell_execute("rm -rf /")` komutu döndürdüğünde, `ToolRegistry` bunu doğrudan çalıştırmamalı; CLI katmanına "Bu komutu onaylıyor musunuz? (Y/N)" şeklinde interrupt sinyali göndermelidir.

### Adım 3: LLM Sarmalayıcısı ve Olay Dinleme (Event Driven Architecture)
1. LLM çağrılarını `EventEmitter` mantığıyla sarmalayın:
   * `agent.on('thought', (text) => ...)`
   * `agent.on('tool_call', (toolName, args) => ...)`
   * `agent.on('response', (text) => ...)`
2. Bu sayede CLI arayüzü, Web UI veya VS Code eklentisi fark etmeksizin aynı `core` kütüphanesini bağlayıp kendi UI state'inizi güncelleyebilirsiniz.

### Adım 4: MCP (Model Context Protocol) Desteği
1. Standart harici araç sağlayıcıları entegre edebilmek için sisteminize `@modelcontextprotocol/sdk` ekleyin.
2. Kullanıcının `.env` veya `config.json` dosyasına eklediği MCP sunucularını açılışta tarayıp `ToolRegistry` içerisine otomatik olarak enjekte edin.
