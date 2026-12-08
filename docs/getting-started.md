# Getting Started

This guide walks you through installing Lathe, verifying your local environment, and launching your first agent coding session.

---

## Installation Options

### Option 1: Astral `uv` Tool (Recommended)

[Astral uv](https://astral.sh/uv) provides isolated, high-speed Python tool execution:

```bash
uv tool install git+https://github.com/AdityaSurse/lathe
uv tool update-shell
```

*(Stable PyPI release alternative: `uv tool install lathe-agent`. To include model merging with `mergekit`: `uv tool install "lathe-agent[merge]"`.)*

### Option 2: pipx

```bash
pipx install lathe-agent
```

### Option 3: Quick Install One-Liners

> **Note:** `install.sh` and `install.ps1` install **uv + Lathe only**. Afterward, you must still complete Steps 4–6 in the Installation Guide: start Ollama (`ollama list` must work), configure your global config (`~/.config/lathe/lathe.toml`) via Path A (`lathe models preset qwen --global`) or Path B (8 GB / CPU manual config), and verify with `lathe config show` and `lathe doctor`.

**Linux / macOS:**
```bash
curl -fsSL https://raw.githubusercontent.com/adityasurse/lathe/main/install.sh | bash
```

**Windows PowerShell:**
```powershell
irm https://raw.githubusercontent.com/adityasurse/lathe/main/install.ps1 | iex
```

---

## Environment Health Check

Before your first session, make sure Ollama is running (`ollama list` works) and your global config points all roles to `backend = "ollama"`, then verify:

```bash
lathe config show
lathe doctor
```

Output checks:
- Python environment version ($\ge 3.11$)
- Git binary and repository root detection
- Ripgrep (`rg`) availability (falls back to Python search if absent)
- Ollama service reachability and installed models
- Hugging Face token verification (masked for security)

---

## Interactive REPL Mode

Launch the full-featured interactive terminal session in your project root:

```bash
cd /path/to/your/project
lathe
```

### REPL Features:
- **@file autocompletion**: Type `@` followed by filename characters to search repository paths.
- **Multiline Editing**: Press `Alt+Enter` (or `Esc+Enter`) to insert newlines without submitting.
- **Cancel Turn**: Press `Ctrl+C` to cancel a streaming completion or halt a tool.
- **Clean Exit**: Type `/exit` or press `Ctrl+D`.

### Built-in Slash Commands:

| Command | Description |
|---|---|
| `/help` | Display interactive command guide |
| `/mode [single\|dual\|auto]` | Switch agent orchestrator mode |
| `/model [role] [name]` | Switch model assigned to role (`coder`, `planner`, `router`) |
| `/tokens` | Display colored breakdown chart of context budget |
| `/compact` | Force compaction of older conversation turns |
| `/diff` | Display working tree unified diff since session start |
| `/checkpoints` | List checkpoint snapshot history |
| `/undo` | Roll back recent agent edits to previous checkpoint |
| `/clear` | Clear conversation history |
| `/stats` | View telemetry table (tokens/sec, latency, call counts) |

---

## Headless CLI Execution

Execute specific tasks directly from your shell without opening the interactive prompt:

```bash
# Autonomous single-shot execution
lathe "Add input validation to src/auth.py and run pytest"

# Explicit dual-model execution
lathe --dual "Refactor the database connection pool across all services"

# Non-interactive automated execution (bypasses permission prompts)
lathe --auto "Fix typos in README.md"
```
