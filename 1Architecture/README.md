<p align="center">
  <img src="https://raw.githubusercontent.com/placeholder/darwin/main/assets/banner.png" alt="Darwin AI Agent Banner" width="100%" />
</p>

<h1 align="center">Darwin AI Agent Framework</h1>

<p align="center">
  <strong>An Autonomous, Extensible, and Core-Driven AI Agent for CLI and Interactive Assistants.</strong>
</p>

<p align="center">
  <a href="#key-features">Key Features</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#installation">Installation</a> •
  <a href="#quick-start">Quick Start</a> •
  <a href="#configuration">Configuration</a> •
  <a href="#roadmap">Roadmap</a> •
  <a href="#contributing">Contributing</a>
</p>

---

## Overview

**Darwin** is an advanced, production-grade autonomous AI agent environment designed to bridges the gap between deep system execution and conversational interface paradigms. Built around a decoupled execution core (`darwin-core`), Darwin can be driven via a high-performance terminal interface (CLI) or integrated into voice-enabled interactive assistant environments (Jarvis Interface).

Unlike rigid LLM wrappers, Darwin features a true **Agent Loop** with dynamic tool execution, memory management, safe shell interactions, and self-correcting code generation capabilities.

```bash
# Execute a task directly in your terminal
darwin "Inspect the current repo, fix failing tests in src/core, and commit the changes"
```

---

## Key Features

- 🧠 **Decoupled Engine Core**: The central execution loop (`darwin-core`) operates independently from any display layer, enabling multi-interface flexibility.
- 💻 **Darwin CLI**: Rich, asynchronous terminal user interface (TUI) featuring syntax highlighting, live streaming response, and human-in-the-loop permission management.
- 🎙️ **Darwin Jarvis Interface**: A daemon/voice-based assistant module leveraging `darwin-core` for proactive tasks, system monitoring, and natural voice interaction.
- 🛡️ **Safe Tool Execution Engine**: Sandbox execution support for terminal commands, filesystem operations, and web requests with strict permission boundaries.
- 🔄 **Self-Correction Loop**: Automatically captures execution errors (e.g., failed unit tests, syntax errors) and iteratively applies fixes until the objective is completed.
- 🔌 **Plugin Architecture**: Modular tool definition protocol allowing developers to extend agent capabilities with simple Python decorartors.

---

## Architecture

Darwin strictly separates business logic from presentation:

```
                  +-----------------------------------+
                  |        Darwin Front-ends          |
                  |                                   |
                  |  [Darwin CLI]    [Darwin Jarvis]  |
                  +-------+-----------------+---------+
                          |                 |
                          +--------+--------+
                                   | (Events / IPC)
                                   v
+-------------------------------------------------------------------+
|                           darwin-core                             |
|                                                                   |
|   +-------------------+   +------------------+   +------------+   |
|   |   Agent Engine    |   |   Tool Runner    |   |  Memory    |   |
|   | (LLM Controller)  |   | (Shell/FS/Web)   |   | (VectorDB) |   |
|   +-------------------+   +------------------+   +------------+   |
+-------------------------------------------------------------------+
```

- **`darwin-core`**: Handles state management, LLM integrations (Claude, OpenAI, Ollama), context condensation, and tool calling.
- **`darwin-cli`**: Terminal rendering layer using `rich` and `prompt_toolkit`.
- **`darwin-jarvis`**: Voice recognition, TTS processing, and daemon-level interaction.

---

## Installation

### Prerequisites

- Python `>= 3.10`
- Virtual environment (recommended: `venv` or `poetry`)

### From Source

```bash
# Clone the repository
git clone https://github.com/your-username/darwin.git
cd darwin

# Install dependencies using Poetry
poetry install

# Alternatively, using pip
pip install -e .
```

---

## Quick Start

### 1. Darwin CLI Mode

Initialize the CLI agent in your current project directory:

```bash
# Start an interactive CLI session
darwin chat

# Run a single autonomous command
darwin run "Create a FastAPI project boilerplate with Docker support"
```

### 2. Darwin Jarvis Mode

Launch the persistent voice/system assistant interface:

```bash
# Start the Jarvis assistant daemon
darwin-jarvis --listen
```

---

## Configuration

Darwin can be configured via environment variables or a global configuration file (`~/.darwin/config.toml`).

```toml
[core]
default_provider = "anthropic" # Options: anthropic, openai, ollama
model = "claude-3-5-sonnet"
temperature = 0.2

[security]
# Options: "ask" (human-in-the-loop), "auto" (auto-pilot), "read-only"
execution_mode = "ask"
allowed_commands = ["git", "pytest", "ls", "cat"]

[jarvis]
stt_engine = "whisper-local"
tts_engine = "elevenlabs"
wake_word = "Hey Darwin"
```

---

## Tool Plugin System

Adding custom tools to `darwin-core` is simple. Decorate any Python function with `@darwin_tool`:

```python
from darwin_core.tools import darwin_tool

@darwin_tool(name="fetch_system_stats", description="Fetches CPU and Memory usage statistics.")
def fetch_system_stats() -> dict:
    import psutil
    return {
        "cpu_percent": psutil.cpu_percent(),
        "memory_percent": psutil.virtual_memory().percent
    }
```

---

## Roadmap

- [x] Initial Core Architecture & Event Pipeline
- [x] Darwin CLI with Streaming & Human-in-the-Loop approvals
- [ ] Darwin Jarvis Voice Engine Integration
- [ ] Long-Term Memory Vector Database Persistence (ChromaDB / Qdrant)
- [ ] Local LLM execution optimizations via Ollama / vLLM
- [ ] Web-based Control Server Interface (Remote Management)

---

## Contributing

Contributions are welcome! Please read our [CONTRIBUTING.md](CONTRIBUTING.md) guide and review the [Code of Conduct](CODE_OF_CONDUCT.md) before submitting Pull Requests.

1. Fork the Repository
2. Create your Feature Branch (`git checkout -b feature/amazing-feature`)
3. Commit your Changes (`git commit -m 'Add amazing feature'`)
4. Push to the Branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

---

## License

Distributed under the MIT License. See `LICENSE` for more information.