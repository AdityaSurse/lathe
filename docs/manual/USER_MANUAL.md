# Lathe User Manual
**Autonomous Terminal AI Coding Agent Powered by Dual Open-Source Models & Automated Merging**

Version 1.3.0 · December 2026

![Lathe Logo](../../assets/logo.png)

---

## Table of Contents

1. [What is Lathe](#1-what-is-lathe)
2. [System Requirements](#2-system-requirements)
3. [Installation Guide](#3-installation-guide)
   - [Before You Start](#before-you-start)
   - [macOS Installation](#macos-installation)
   - [Windows Installation](#windows-installation)
   - [Linux Installation](#linux-installation)
   - [No Graphics Card? Running on CPU](#no-graphics-card-running-on-cpu)
   - [No GPU? Use a free cloud key](#no-gpu-use-a-free-cloud-key)
   - [Hybrid mode](#hybrid-mode)
   - [Keeping your code private](#keeping-your-code-private)
   - [Updating Lathe](#updating-lathe)
   - [Uninstalling Lathe](#uninstalling-lathe)
4. [Troubleshooting Guide](#4-troubleshooting-guide)
   - [Decision Flowchart: Lathe Won't Answer](#decision-flowchart-lathe-wont-answer)
   - [Troubleshooting Summary Table](#troubleshooting-summary-table)
   - [Common Problems & Exact Fixes](#common-problems--exact-fixes)
   - [Still Stuck? Diagnostic Support](#still-stuck-diagnostic-support)
5. [Quick Start: First Session in 5 Minutes](#5-quick-start-first-session-in-5-minutes)
6. [Core Concepts](#6-core-concepts)
   - [Model Roles: Planner, Coder, Reviewer, Router](#model-roles)
   - [Execution Modes: Single, Dual, Auto](#execution-modes)
   - [Tools, Permissions, and Checkpoints](#tools-permissions-and-checkpoints)
7. [Feature Guide](#7-feature-guide)
   - [Interactive Terminal REPL](#interactive-terminal-repl)
   - [One-Shot Task Execution](#one-shot-task-execution)
   - [Dual-Model Orchestration](#dual-model-orchestration)
   - [Automated Code Reviewer & Retry Loop](#automated-code-reviewer--retry-loop)
   - [Intelligent Task Router](#intelligent-task-router)
   - [Workspace Tools: Read, Write, Edit, Shell, Git](#workspace-tools)
   - [Permission Engine & Always-Allow Rules](#permission-engine--always-allow-rules)
   - [Git Checkpoints & Instant Undo](#git-checkpoints--instant-undo)
   - [Tree-Sitter Repository Symbol Map](#tree-sitter-repository-symbol-map)
   - [Semantic Code Vector Indexing & Search](#semantic-code-vector-indexing--search)
   - [Context Budget Allocation & Automatic Compaction](#context-budget-allocation--automatic-compaction)
   - [Session Persistence & Resumption](#session-persistence--resumption)
   - [LATHE.md Project Memory](#lathemd-project-memory)
   - [Custom Slash Commands](#custom-slash-commands)
   - [Model Management: Search, Pull, Probe, Use](#model-management)
   - [Model Merging: SLERP, TIES, DARE & Colab Export](#model-merging)
   - [GGUF Conversion & Ollama Integration](#gguf-conversion--ollama-integration)
   - [Lathe Mini-Bench Evaluation Suite](#lathe-mini-bench-evaluation-suite)
   - [Model Context Protocol (MCP) Client](#model-context-protocol-mcp-client)
8. [Complete CLI Command Reference](#8-complete-cli-command-reference)
9. [Complete Slash Command Reference](#9-complete-slash-command-reference)
10. [Configuration Reference (lathe.toml)](#10-configuration-reference-lathetoml)
11. [Choosing & Sizing Models](#11-choosing--sizing-models)
12. [Using Google Gemma](#12-using-google-gemma)
   - [Why Gemma?](#why-gemma)
   - [Model Sizes & Memory Footprint](#model-sizes--memory-footprint)
   - [Hardware Sizing Guidance](#hardware-sizing-guidance)
   - [Preset Comparison: Qwen vs Gemma vs Mixed vs Lite](#preset-comparison-qwen-vs-gemma-vs-mixed-vs-lite)
   - [Switching Presets in Lathe](#switching-presets-in-lathe)
   - [Gemma Architecture & Compatibility Features](#gemma-architecture--compatibility-features)
13. [Safety, Threat Model & Blocked Commands](#13-safety-threat-model--blocked-commands)
14. [Frequently Asked Questions (FAQ)](#14-frequently-asked-questions-faq)
15. [Keyboard Shortcuts](#15-keyboard-shortcuts)
16. [Glossary of Terms](#16-glossary-of-terms)

---

## 1. What is Lathe

**Lathe** is an open-source, local-first terminal AI coding agent (similar to Claude Code or Cursor Agent mode) designed to run autonomously against your codebase using local and open-source Large Language Models.

Unlike conventional cloud-tethered assistants, Lathe is architected around three foundational principles:

1. **Local Privacy & Zero Telemetry**: Your source code, file structures, and intellectual property remain entirely on your local workstation. Lathe sends zero telemetry, diagnostics, or tracking payloads to external servers.
2. **Dual-Model Specialization**: High-capacity reasoning models (such as `DeepSeek-R1` or large Qwen variants) construct structured, verifiable execution plans, while high-throughput coding models (such as `Qwen2.5-Coder-7B`) implement focused code changes with atomic file operations.
3. **Defense-in-Depth Safety Architecture**: Every workspace modification is preceded by an isolated Git shadow checkpoint. Dangerous shell patterns are blocked by hardcoded security filters, and all write operations require interactive authorization unless explicitly whitelisted.

```mermaid
flowchart TD
    User["User Prompt / Instruction"] --> Router["Router Classifier\n(Qwen2.5-Coder-1.5B)"]
    Router -->|Question / Q&A| Chat["Chat Loop\n(Read-Only Tools)"]
    Router -->|Single File Change| Single["Single Mode\n(Coder Model)"]
    Router -->|Multi-File / Refactor| Dual["Dual Mode\n(Planner + Coder)"]

    Dual --> Planner["1. Planner Step\nJSON Schema Plan"]
    Planner --> Checklist["2. Live Checklist Approval"]
    Checklist --> Coder["3. Coder Execution\nFocused Context"]
    Coder --> Reviewer["4. Reviewer Verification\nRubric & Unit Tests"]

    Reviewer -->|Approve| Checkpoint["Git Checkpoint & Commit"]
    Reviewer -->|Revise| Coder

    Single --> Tools["Tool Engine"]
    Coder --> Tools
    Tools --> Permissions{"Permission Engine"}
    Permissions -->|Allow| Workspace["Project Workspace\n(Files & Tests)"]
    Permissions -->|Deny| Halt["Halt & Report"]
```

---

## 2. System Requirements

Lathe runs on standard modern desktop and server hardware. Because Lathe uses quantized GGUF models via Ollama or local Hugging Face checkpoints, memory requirements scale with your chosen model tier:

| Hardware Tier | Recommended RAM | Target Models | Supported Modes | Storage Needed |
| :--- | :--- | :--- | :--- | :--- |
| **Minimal / Laptop** | 8 GB Unified / RAM | `Qwen2.5-Coder-1.5B` (Router & Coder) | Single, Auto | 5 GB SSD |
| **Recommended** | 16 GB Unified / RAM | `Qwen2.5-Coder-7B` (Coder) + 1.5B (Router) + HF API Planner | Single, Dual, Auto | 15 GB SSD |
| **Heavy Workstation** | 32 GB – 64 GB+ RAM | `Qwen2.5-Coder-32B` (Coder) + `DeepSeek-R1-14B` (Planner) | Single, Dual, Auto | 45 GB SSD |
| **Cloud API Only** | 4 GB RAM | Any Hugging Face / OpenAI-compatible endpoint | Single, Dual, Auto | 1 GB SSD |

### Operating System & Runtime Support
- **macOS**: macOS 12 (Monterey) or later on Apple Silicon (M1/M2/M3/M4) or Intel x86_64. Metal GPU acceleration is supported automatically via Ollama.
- **Linux**: Ubuntu 20.04+, Debian 11+, Fedora 38+, Arch Linux, or any modern Linux distribution with glibc >= 2.31. NVIDIA CUDA and AMD ROCm acceleration supported via Ollama.
- **Windows**: Windows 10/11 64-bit via PowerShell 7+ or Windows Subsystem for Linux (WSL2).
- **Python**: Python 3.11, 3.12, or 3.13 (Python 3.10 and earlier are not supported).
- **Git**: Git 2.30+ installed and available on your system `PATH`.
- **Internet Access**: Required only for initial tool installation and downloading model weights. Once downloaded, local execution is 100% offline.

---

## 3. Installation Guide

This chapter walks you step-by-step through setting up Lathe on your computer. Even if you have never used a command-line terminal before, you can follow along by copy-pasting the exact commands below in order.

---

### Before You Start

Review the hardware and software prerequisites below before downloading models or installing Lathe.

#### Hardware & System Requirements

| Requirement | Minimum | Recommended | Notes |
| :--- | :--- | :--- | :--- |
| **Operating System** | macOS 12+, Windows 10/11, or modern Linux | macOS 14+ (Apple Silicon), Windows 11, Ubuntu 22.04+ | 64-bit OS required across all platforms. |
| **System RAM** | 8 GB Unified Memory / RAM | 16 GB+ Unified Memory / RAM | Models run in RAM / VRAM via Ollama. |
| **Free Disk Space** | 10 GB SSD | 15–25 GB SSD | Needed for model weights and tool caching. |
| **Internet Access** | Broadband (initial setup only) | Broadband (initial setup only) | Needed once for downloads; runtime execution is 100% offline. |

#### Which Models for My RAM?

Lathe uses Ollama to run compact, quantized language models directly on your hardware. Pick the path matching your available RAM:

| System RAM / Hardware | Recommended Setup Path | Planner Model | Coder Model | Router Model | Embeddings Model |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **16 GB+ RAM** (Recommended) | **Path A** (`lathe models preset qwen --global`) | `DeepSeek-R1-Distill-Qwen-7B` | `Qwen2.5-Coder-7B` (bartowski) | `Qwen2.5-Coder-1.5B` | `nomic-embed-text` |
| **16 GB+ RAM (Gemma Alt.)** | **Path A** (`lathe models preset gemma --global`) | `gemma4:e4b` | `gemma4:e4b` | `gemma4:e2b` | `nomic-embed-text` |
| **8 GB RAM or No GPU** | **Path B** (Manual global config, `mode = "single"`) | `gemma4:e2b` | `Qwen2.5-Coder-1.5B` | `Qwen2.5-Coder-1.5B` | `nomic-embed-text` |

> [!WARNING]
> **Always use the single-file bartowski 7B model tag:**
> When using the 7B coder model, always use `hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M`. Never pull the upstream sharded 7B Qwen GGUF repo directly—it distributes split chunk files that Ollama cannot assemble.

> [!IMPORTANT]
> **Before you edit any config:**
> - **Do not rely on `lathe config init` defaults** for a local-only setup—it defaults `planner` to `backend = "hf"` (requiring `HF_TOKEN`) and references the sharded upstream 7B Qwen tag.
> - **Do not use `lathe models use`** to configure Lathe globally—it edits only `./lathe.toml` in the current project folder, never `~/.config/lathe/lathe.toml`.

<div style="page-break-before: always;"></div>

### macOS Installation

Follow these steps in the macOS **Terminal** app. To open Terminal, press `Cmd + Space`, type `Terminal`, and press `Enter`.

#### Step 1 — Install `uv`
Install Astral `uv`, the package manager used to install Lathe in an isolated environment.
```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```
**Close and reopen your terminal** so your shell loads the `uv` command.

**✓ Check:**
```bash
uv --version
```
*Expected output:* `uv 0.x.x` (or newer).

#### Step 2 — Install Git
Install Git and Apple Command Line Developer Tools so Lathe can track edits and create `/undo` checkpoints.
```bash
xcode-select --install
```
*(If a popup appears, click **Install**. If Git is already installed, skip straight to the check below.)*

**✓ Check:**
```bash
git --version
```
*Expected output:* `git version 2.x.x` (or newer).

#### Step 3 — Install Lathe
Install the latest Lathe build (or use the stable PyPI release `uv tool install lathe-agent`) and add it to your shell `PATH`.
```bash
uv tool install git+https://github.com/AdityaSurse/lathe
uv tool update-shell
```
*(Stable PyPI alternative: `uv tool install lathe-agent`.)*

**Close and reopen your terminal** so the `lathe` command is available.

**✓ Check:**
```bash
lathe --version
```
*Expected output:* `lathe version 1.0.0` (or current version).

#### Step 4 — Install Ollama and Start It
Download and install Ollama from [ollama.com/download](https://ollama.com/download) (or run `brew install --cask ollama`), then **open the Ollama app** from your Applications folder and confirm the llama icon appears in the top menu bar.
```bash
ollama list
```

**✓ Check:**
Running `ollama list` returns cleanly without connection errors (an empty list is fine if you haven't pulled models yet).

> [!WARNING]
> **Do not continue until `ollama list` works — every later step needs Ollama running.**

#### Step 5 — Run the Setup Wizard (`lathe setup`)
Run the interactive setup wizard — it checks your Mac's RAM and Apple Silicon GPU, recommends `lite` (`~2.5 GB`) or `qwen` (`~11 GB`), downloads & probes your models, writes `~/.config/lathe/lathe.toml`, and verifies the router with a live test prompt:
```bash
lathe setup
```
**✓ Check:**
Setup finishes with `Lathe Setup Complete!` and prints the router's reply.

> [!TIP]
> **Advanced / Manual Setup (Path A & Path B Fallback):**
> If you prefer configuring models manually instead of `lathe setup`:
> 1. Check RAM: `echo "$(( $(sysctl -n hw.memsize) / 1024 / 1024 / 1024 )) GB"`
> 2. **Path A — 16 GB+ RAM (Recommended):** Downloads ~11 GB (`Qwen2.5-Coder-7B`, `DeepSeek-R1-Distill-Qwen-7B`, `Qwen2.5-Coder-1.5B`) and writes global config:
>    ```bash
>    lathe models preset qwen --global
>    ollama pull nomic-embed-text
>    ```
>    *(Gemma alternative: `lathe models preset gemma --global`.)*
> 3. **Path B — 8 GB RAM or No GPU:** Use the `lite` preset (`mode = "single"`, `gemma4:e2b` + `Qwen2.5-Coder-1.5B`), or write `~/.config/lathe/lathe.toml` by hand:
>    ```bash
>    lathe models preset lite --global
>    ollama pull nomic-embed-text
>    ```
>    Or open `~/.config/lathe/lathe.toml` (`mkdir -p ~/.config/lathe && touch ~/.config/lathe/lathe.toml && open -e ~/.config/lathe/lathe.toml`) and paste:
>    ```toml
>    [settings]
>    mode = "single"
>
>    [roles.planner]
>    backend = "ollama"
>    model = "gemma4:e2b"
>    context_window = 8192
>
>    [roles.coder]
>    backend = "ollama"
>    model = "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M"
>    context_window = 8192
>
>    [roles.router]
>    backend = "ollama"
>    model = "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M"
>    context_window = 8192
>    ```

#### Step 6 — Verify Your Setup
Confirm every role uses the local `ollama` backend (none may say `hf`) and run the system health diagnostics (`HF_TOKEN` showing `Warning` is completely fine and optional for local Ollama setups).
```bash
lathe config show
lathe doctor
```
**✓ Check:**
`lathe config show` lists `backend=ollama` for `planner`, `coder`, and `router` (none say `hf`), and `lathe doctor` prints `Pass` for Python, Git, and Ollama Service.

#### Step 7 — First Run
Create and enter a dedicated project folder (never run Lathe in your home directory), initialize Git, start Lathe, and say `hi` (note: on CPU, the first answer can take 30–90 seconds while the model loads).
```bash
mkdir -p ~/lathe-playground
cd ~/lathe-playground
git init -b main
lathe
```
At the `lathe>` prompt, type:
```text
hi
```
**✓ Check:**
Lathe replies cleanly to `hi` in the terminal. Type `/exit` or press `Ctrl + D` to quit.

> [!CAUTION]
> **Common Mistakes — Read Before Troubleshooting**
> - **Running `lathe config init` and keeping its defaults:** Sets `planner` to `backend = "hf"` and causes `HF_TOKEN` errors (plus a sharded Qwen coder tag). **Fix:** Follow Path A or Path B above instead.
> - **Running `lathe models preset ...` while Ollama is closed:** Fails and writes nothing. **Fix:** Open the Ollama app, verify `ollama list` works, then rerun the preset command.
> - **Using `lathe models use` to fix the global config:** `lathe models use` only edits `./lathe.toml` in the current folder, never `~/.config/lathe/lathe.toml`.
> - **Using an upstream sharded 7B Qwen GGUF repo instead of `bartowski`:** Upstream repo is sharded and cannot be pulled. **Fix:** Always use `hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M`.
> - **Windows `"Failed to connect to Ollama at localhost"`:** Add `base_url = "http://127.0.0.1:11434"` to each `[roles.*]` block in `lathe.toml`.
> - **Pasting several commands on one line in PowerShell:** Causes syntax errors. **Fix:** Run one command per line.
> - **Running PowerShell as administrator / from `C:\WINDOWS\system32`:** Use a normal PowerShell window and `cd` into a project folder.

*(Optional performance tip for macOS: run `launchctl setenv OLLAMA_KEEP_ALIVE 30m`, `launchctl setenv OLLAMA_FLASH_ATTENTION 1`, and `launchctl setenv OLLAMA_KV_CACHE_TYPE q8_0`, then quit and reopen Ollama. Only if using cloud `backend = "hf"` models, set `export HF_TOKEN="hf_your_real_token"` in `~/.zshrc`; never commit or screenshot your token.)*

<div style="page-break-before: always;"></div>

### Windows Installation

Follow these steps in normal **Windows PowerShell** (not "Run as administrator", and **not** Command Prompt `cmd.exe`). Press the `Windows Key`, type `PowerShell`, and press `Enter`. Run **one command per line**.

*(If PowerShell says running scripts is disabled, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` and answer `Y` before Step 1.)*

#### Step 1 — Install `uv`
Install Astral `uv` using the official Windows PowerShell installer.
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```
**Close and reopen PowerShell** so `uv` is loaded into your `PATH`.

**✓ Check:**
```powershell
uv --version
```
*Expected output:* `uv 0.x.x` (or newer).

#### Step 2 — Install Git
Install Git for Windows using `winget` so Lathe can manage repositories and `/undo` checkpoints.
```powershell
winget install --id Git.Git -e
```
**Close and reopen PowerShell** after installation finishes.

**✓ Check:**
```powershell
git --version
```
*Expected output:* `git version 2.x.x.windows.x` (or newer).

#### Step 3 — Install Lathe
Install Lathe (or use the stable PyPI release `uv tool install lathe-agent`) and update your shell path.
```powershell
uv tool install git+https://github.com/AdityaSurse/lathe
uv tool update-shell
```
*(Stable PyPI alternative: `uv tool install lathe-agent`.)*

**Close and reopen PowerShell** so the `lathe` command is recognized.

**✓ Check:**
```powershell
lathe --version
```
*Expected output:* `lathe version 1.0.0` (or current version).

#### Step 4 — Install Ollama and Start It
Install Ollama using `winget` (or download from [ollama.com/download/windows](https://ollama.com/download/windows)), then **open Ollama from the Windows Start menu** and confirm the llama icon appears in the system tray (bottom-right).
```powershell
winget install --id Ollama.Ollama -e
```
Open Ollama from the Start menu, then verify:
```powershell
ollama list
```
**✓ Check:**
Running `ollama list` completes without connection errors.

> [!WARNING]
> **Do not continue until `ollama list` works — every later step needs Ollama running.**

#### Step 5 — Run the Setup Wizard (`lathe setup`)
Run the interactive setup wizard — it detects your RAM and GPU, recommends `lite` (`~2.5 GB`) or `qwen` (`~11 GB`), downloads & probes your models, writes `C:\Users\<name>\.config\lathe\lathe.toml`, and verifies the router with a live test prompt:
```powershell
lathe setup
```
**✓ Check:**
Setup finishes with `Lathe Setup Complete!` and prints the router's reply.

> [!TIP]
> **Advanced / Manual Setup (Path A & Path B Fallback):**
> If you prefer configuring models manually instead of `lathe setup`:
> 1. Check RAM: `[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)`
> 2. **Path A — 16 GB+ RAM:** `lathe models preset qwen --global` (downloads ~11 GB), then `ollama pull nomic-embed-text`. *(Gemma alternative: `lathe models preset gemma --global`.)*
> 3. **Path B — 8 GB RAM or No GPU:** `lathe models preset lite --global` and `ollama pull nomic-embed-text`, or create `$HOME\.config\lathe\lathe.toml` manually in Notepad (`New-Item -ItemType Directory -Force -Path "$HOME\.config\lathe"` then `notepad "$HOME\.config\lathe\lathe.toml"`) with `base_url = "http://127.0.0.1:11434"` in each role:
>    ```toml
>    [settings]
>    mode = "single"
>
>    [roles.planner]
>    backend = "ollama"
>    model = "gemma4:e2b"
>    context_window = 8192
>    base_url = "http://127.0.0.1:11434"
>
>    [roles.coder]
>    backend = "ollama"
>    model = "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M"
>    context_window = 8192
>    base_url = "http://127.0.0.1:11434"
>
>    [roles.router]
>    backend = "ollama"
>    model = "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M"
>    context_window = 8192
>    base_url = "http://127.0.0.1:11434"
>    ```

#### Step 6 — Verify Your Setup
Confirm every role displays `backend=ollama` (none may say `hf`) and check diagnostics (`HF_TOKEN` showing `Warning` is fine and optional).
```powershell
lathe config show
lathe doctor
```
**✓ Check:**
`lathe config show` shows `backend=ollama` for `planner`, `coder`, and `router` (none say `hf`), and `lathe doctor` shows `Pass` for Python, Git, and Ollama Service.

#### Step 7 — First Run
Create and enter a dedicated project folder (never run Lathe from your home folder or `C:\WINDOWS\system32`), initialize Git, start Lathe, and say `hi` (note: on CPU, the first answer can take 30–90 seconds while the model loads).
```powershell
New-Item -ItemType Directory -Force -Path "$HOME\lathe-playground"
Set-Location "$HOME\lathe-playground"
git init -b main
lathe
```
At the `lathe>` prompt, type:
```text
hi
```
**✓ Check:**
Lathe replies to `hi` in PowerShell. Type `/exit` or press `Ctrl + D` to quit.

> [!CAUTION]
> **Common Mistakes — Read Before Troubleshooting**
> - **Running `lathe config init` and keeping its defaults:** Sets `planner` to `backend = "hf"` and causes `HF_TOKEN` errors (plus a sharded Qwen coder tag). **Fix:** Follow Path A or Path B above instead.
> - **Running `lathe models preset ...` while Ollama is closed:** Fails and writes nothing. **Fix:** Open Ollama from the Start menu, check `ollama list`, then rerun the preset command.
> - **Using `lathe models use` to fix the global config:** `lathe models use` only edits `./lathe.toml` in the current folder, never `$HOME\.config\lathe\lathe.toml`.
> - **Using an upstream sharded 7B Qwen GGUF repo instead of `bartowski`:** Upstream repo is sharded and cannot be pulled. **Fix:** Always use `hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M`.
> - **Windows `"Failed to connect to Ollama at localhost"`:** Add `base_url = "http://127.0.0.1:11434"` to each `[roles.*]` block in `lathe.toml`.
> - **Pasting several commands on one line in PowerShell:** Fails with positional parameter errors. **Fix:** Run one command per line.
> - **Running PowerShell as administrator / from `C:\WINDOWS\system32`:** Use a normal PowerShell window and `cd` into a project folder.

*(Optional Windows tips: set `setx HF_TOKEN "hf_your_real_token"` only if using cloud `backend = "hf"` models, then reopen PowerShell; never commit or screenshot your token. If exposed, revoke it on huggingface.co → Settings → Access Tokens.)*

<div style="page-break-before: always;"></div>

### Linux Installation

Follow these steps in your Linux terminal (commands below use `apt` for Ubuntu/Debian; on Fedora use `dnf` and on Arch use `pacman`).

#### Step 1 — Install `uv`
Ensure `curl` is installed and install Astral `uv`.
```bash
sudo apt update && sudo apt install -y curl
curl -LsSf https://astral.sh/uv/install.sh | sh
```
**Close and reopen your terminal** so `uv` is on your `PATH`.

**✓ Check:**
```bash
uv --version
```
*Expected output:* `uv 0.x.x` (or newer).

#### Step 2 — Install Git
Install Git so Lathe can manage repositories and create `/undo` checkpoints.
```bash
sudo apt install -y git
```
**✓ Check:**
```bash
git --version
```
*Expected output:* `git version 2.x.x` (or newer).

#### Step 3 — Install Lathe
Install Lathe (or use the stable PyPI release `uv tool install lathe-agent`) and update your shell `PATH`.
```bash
uv tool install git+https://github.com/AdityaSurse/lathe
uv tool update-shell
```
*(Stable PyPI alternative: `uv tool install lathe-agent`.)*

**Close and reopen your terminal** so `lathe` is recognized.

**✓ Check:**
```bash
lathe --version
```
*Expected output:* `lathe version 1.0.0` (or current version).

#### Step 4 — Install Ollama and Start It
Install Ollama via the official script and start the `ollama` system service.
```bash
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl start ollama
```
**✓ Check:**
```bash
ollama list
```
*Expected output:* Returns cleanly without connection errors.

> [!WARNING]
> **Do not continue until `ollama list` works — every later step needs Ollama running.**

#### Step 5 — Run the Setup Wizard (`lathe setup`)
Run the interactive setup wizard — it checks your RAM and NVIDIA GPU, recommends `lite` (`~2.5 GB`) or `qwen` (`~11 GB`), downloads & probes your models, writes `~/.config/lathe/lathe.toml`, and verifies the router with a live test prompt:
```bash
lathe setup
```
**✓ Check:**
Setup finishes with `Lathe Setup Complete!` and prints the router's reply.

> [!TIP]
> **Advanced / Manual Setup (Path A & Path B Fallback):**
> If you prefer configuring models manually instead of `lathe setup`:
> 1. Check RAM: `free -h`
> 2. **Path A — 16 GB+ RAM:** `lathe models preset qwen --global` (downloads ~11 GB) and `ollama pull nomic-embed-text`. *(Gemma alternative: `lathe models preset gemma --global`.)*
> 3. **Path B — 8 GB RAM or No GPU:** `lathe models preset lite --global` and `ollama pull nomic-embed-text`, or edit `~/.config/lathe/lathe.toml` in `nano` (`mkdir -p ~/.config/lathe && nano ~/.config/lathe/lathe.toml`):
>    ```toml
>    [settings]
>    mode = "single"
>
>    [roles.planner]
>    backend = "ollama"
>    model = "gemma4:e2b"
>    context_window = 8192
>
>    [roles.coder]
>    backend = "ollama"
>    model = "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M"
>    context_window = 8192
>
>    [roles.router]
>    backend = "ollama"
>    model = "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M"
>    context_window = 8192
>    ```

#### Step 6 — Verify Your Setup
Confirm every role displays `backend=ollama` (none may say `hf`) and run diagnostics (`HF_TOKEN` showing `Warning` is fine and optional).
```bash
lathe config show
lathe doctor
```
**✓ Check:**
`lathe config show` lists `backend=ollama` for `planner`, `coder`, and `router`, and `lathe doctor` reports `Pass` for Python, Git, and Ollama Service.

#### Step 7 — First Run
Create and enter a dedicated project folder (never run Lathe from your home directory or `/`), initialize Git, start Lathe, and say `hi` (note: on CPU, the first answer can take 30–90 seconds while the model loads).
```bash
mkdir -p ~/lathe-playground
cd ~/lathe-playground
git init -b main
lathe
```
At the `lathe>` prompt, type:
```text
hi
```
**✓ Check:**
Lathe responds to `hi`. Type `/exit` or press `Ctrl + D` to quit.

> [!CAUTION]
> **Common Mistakes — Read Before Troubleshooting**
> - **Running `lathe config init` and keeping its defaults:** Sets `planner` to `backend = "hf"` and causes `HF_TOKEN` errors (plus a sharded Qwen coder tag). **Fix:** Follow Path A or Path B above instead.
> - **Running `lathe models preset ...` while Ollama is closed:** Fails and writes nothing. **Fix:** Start Ollama (`sudo systemctl start ollama`), verify `ollama list`, then rerun the preset command.
> - **Using `lathe models use` to fix the global config:** `lathe models use` only edits `./lathe.toml` in the current folder, never `~/.config/lathe/lathe.toml`.
> - **Using an upstream sharded 7B Qwen GGUF repo instead of `bartowski`:** Upstream repo is sharded and cannot be pulled. **Fix:** Always use `hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M`.
> - **Windows `"Failed to connect to Ollama at localhost"`:** Add `base_url = "http://127.0.0.1:11434"` to each `[roles.*]` block in `lathe.toml`.
> - **Pasting several commands on one line in PowerShell:** Fails with positional parameter errors. **Fix:** Run one command per line.
> - **Running PowerShell as administrator / from `C:\WINDOWS\system32`:** Use a normal PowerShell window and `cd` into a project folder.

*(Optional performance tip for Linux: add `OLLAMA_KEEP_ALIVE=30m` via `sudo systemctl edit ollama` and run `sudo systemctl restart ollama`. Only if using cloud `backend = "hf"` models, set `export HF_TOKEN="hf_your_real_token"` in `~/.bashrc`; never commit or screenshot your token.)*

---

### No Graphics Card? Running on CPU

You do not need a dedicated GPU (NVIDIA, AMD, or Apple Silicon) to run Lathe. Ollama executes compact quantized GGUF models across standard multi-core CPUs:

- **Follow Path B**: Use `gemma4:e2b` and `hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M` (~1.2 GB RAM each) with `[settings] mode = "single"`.
- **Expect 30–90 seconds for the first answer**: Ollama loads weights into system RAM on the first prompt; follow-up responses stream much faster.
- **Optional cloud planner**: If you want heavier planning without local CPU load, configure `[roles.planner]` with `backend = "hf"` using a model that has Inference Providers enabled on Hugging Face and set `HF_TOKEN`.

---

### No GPU? Use a free cloud key

If you have no GPU or prefer not to download local model weights, you can run Lathe completely against free-tier or hosted cloud APIs without installing Ollama. Run `lathe setup` and choose **cloud**, or manage keys anytime with `lathe keys`. Keys are stored securely in your OS keychain (`keyring`) with automatic fallback to environment variables, and are never printed or written into `lathe.toml`. On first cloud use in a session, Lathe prints a one-line notice: `Using <provider> — your code is sent to their servers.`

1. **Google Gemini (`gemini`)** — free tier (`GEMINI_API_KEY`)
   - Visit `https://aistudio.google.com/apikey`, sign in with Google, and click **Create API key**.
   - Run `lathe setup` → choose **cloud** → **gemini** (or run `lathe keys set gemini`) and paste your key (hidden input).
2. **Groq (`groq`)** — fast free inference (`GROQ_API_KEY`)
   - Visit `https://console.groq.com/keys`, sign in, and click **Create API Key**.
   - Run `lathe setup` → choose **cloud** → **groq** (or run `lathe keys set groq`) and paste your key.
3. **OpenRouter (`openrouter`)** — free & hosted models (`OPENROUTER_API_KEY`)
   - Visit `https://openrouter.ai/keys`, sign in, and click **Create Key**.
   - Run `lathe setup` → choose **cloud** → **openrouter** (or run `lathe keys set openrouter`) and paste your key.
4. **Hugging Face (`huggingface`)** — Inference Providers (`HF_TOKEN`)
   - Visit `https://huggingface.co/settings/tokens`, click **New token**, enable **Make calls to Inference Providers**, and copy the token.
   - Run `lathe setup` → choose **cloud** → **huggingface** (or run `lathe keys set huggingface`) and paste your token.
5. **Custom OpenAI-Compatible (`custom`)** — any endpoint (`OPENAI_API_KEY`)
   - Gather your OpenAI-compatible `base_url` and API key.
   - Run `lathe setup` → choose **cloud** → **custom** (or `lathe keys set custom`), enter the URL, and paste your key.

`lathe setup` automatically queries the provider's `/models` endpoint so you can pick live model IDs for **coder** and **planner / router**, runs a quick test question, and writes `~/.config/lathe/lathe.toml` with `backend = "openai_compat"` (or `"hf"` for Hugging Face), `provider`, and `base_url`.

```bash
lathe keys list             # Inspect configured providers (keys masked)
lathe keys set gemini       # Save or update API key in OS keychain
lathe keys remove gemini    # Remove API key from OS keychain
```

---

### Hybrid mode

Hybrid mode pairs fast local models with a cloud planner reserved strictly for hard tasks:
- **Chat and simple tasks** (greetings, conceptual questions, single-file edits) execute locally via your Ollama `router` and `coder` roles — zero cloud latency or data egress.
- **Complex tasks** (multi-file refactors, new architectures) invoke your configured cloud `planner` when `privacy = "allow-cloud"`.

Run `lathe setup` and select **`hybrid` ("Local + cloud for hard tasks")** to configure local coder/router models alongside a cloud planner automatically.

---

### Keeping your code private

Control whether Lathe may contact cloud providers using `[settings] privacy`:

```toml
[settings]
privacy = "local-only"   # or "allow-cloud"
```

- **Smart default:** Lathe defaults to `"local-only"` unless a cloud role is configured in `lathe.toml`.
- **Live toggle:** Use `/privacy local-only` or `/privacy allow-cloud` inside any REPL session.
- **Automatic refusal & local fallback:** When `privacy = "local-only"`, any role configured with a cloud backend (`hf` or cloud `openai_compat`) is refused with a clear warning and Lathe automatically falls back to a local Ollama model.
- **At-a-glance status:** The REPL status bar displays `🔒 local` when local-only or `☁️ <provider>` when cloud is active, and `lathe doctor` reports the locality (`Local` vs. `Cloud`) of every role (`planner`, `coder`, `reviewer`, `router`).

---

### Updating Lathe

To update Lathe to the latest build across any OS:
```bash
uv tool install --force git+https://github.com/AdityaSurse/lathe
```
*(Or update the stable PyPI package with `uv tool upgrade lathe-agent`.)*

**✓ Check:**
```bash
lathe --version
```
*Expected output:* Displays the updated version string.

---

### Uninstalling Lathe

1. **Uninstall Lathe:** `uv tool uninstall lathe-agent`
2. **Remove configuration & cache:** `rm -rf ~/.config/lathe ~/.lathe` (macOS/Linux) or `Remove-Item -Recurse -Force "$HOME\.config\lathe", "$HOME\.lathe"` (PowerShell).
3. **Remove pulled models (optional):** `ollama rm hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M`, `ollama rm gemma4:e2b`, `ollama rm nomic-embed-text`.

---

---

<div style="page-break-before: always;"></div>

## 4. Troubleshooting Guide

When setting up or operating a local AI agent, issues typically stem from three areas: Ollama runtime connectivity, model configuration mismatch, or workspace directory guards. Use the interactive decision flowchart and diagnosis tables below to resolve any issue in seconds.

### Decision Flowchart: Lathe Won't Answer

Follow this sequence if Lathe appears stuck, fails to respond, or prints an error during launch:

```mermaid
flowchart TD
    Start["Lathe Won't Answer / Stuck?"] --> Q1{"Is Ollama running?"}
    Q1 -- No --> A1["Open Ollama app (Start Menu / Applications)<br/>or run: sudo systemctl start ollama"]
    Q1 -- Yes --> Q2{"Is the model pulled?"}
    
    Q2 -- No --> A2["Check: ollama list<br/>Pull missing model: ollama pull &lt;model-name&gt;"]
    Q2 -- Yes --> Q3{"Is global config pointing to model?"}
    
    Q3 -- No --> A3["Check: lathe config show<br/>Update ~/.config/lathe/lathe.toml"]
    Q3 -- Yes --> Q4{"Are you in a project folder?"}
    
    Q4 -- No --> A4["Lathe blocks home / system32 folders.<br/>cd into a project folder (e.g. cd ~/lathe-playground)"]
    Q4 -- Yes --> Q5["Wait for First Load<br/>CPU / first inference can take 30–90s<br/>Check: ollama ps"]
```

---

### Troubleshooting Summary Table

| # | Symptom / Error | Root Cause | Solution Summary |
| :-: | :--- | :--- | :--- |
| **1** | Global config warning in `lathe doctor`, wrong models in banner, or `HF_TOKEN` error after `lathe config init` | `lathe.toml` missing, or `lathe config init` defaults left in place (`planner` = `hf`, sharded 7B Qwen tag) | Follow **Path A** (`lathe models preset qwen --global` with Ollama running) or **Path B** (create `~/.config/lathe/lathe.toml` by hand), then verify with `lathe config show`. |
| **2** | `Failed to connect to Ollama at http://localhost:11434` | Ollama daemon closed or IPv6/IPv4 binding issue on Windows | Launch Ollama app; on Windows set `base_url = "http://127.0.0.1:11434"` or `setx OLLAMA_HOST "127.0.0.1:11434"`. |
| **3** | `ollama serve`: `Only one usage of each socket address is permitted` | Ollama is already running in background | Harmless! Do not run `ollama serve`; launch `lathe` directly. |
| **4** | `lathe doctor` shows `Ollama Service: Warning — Not reachable` | Ollama desktop application is closed | Open Ollama from Start Menu / Applications; enable "Start at login". |
| **5** | `Error: Unknown model preset '<name>'` | Only `qwen`, `gemma`, and `mixed` presets exist | Use `qwen`, `gemma`, or `mixed` (Path A), or configure `~/.config/lathe/lathe.toml` by hand for 8 GB RAM / CPU (Path B). |
| **6** | Model not found / not pulled | Configured model ID has not been downloaded | Run `ollama list`, then `ollama pull <model-id>`. |
| **7** | `This tag is a sharded GGUF` when pulling | Upstream repository split weights into un-assemblable chunks | Pull single-file quant: `hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M`. |
| **8** | `HF_TOKEN` shows Warning in `lathe doctor` | No Hugging Face token detected in environment | Completely optional! Safely ignore unless using `backend = "hf"`. |
| **9** | Unauthenticated HF requests or symlinks warning | Standard informational warnings from `huggingface_hub` | Harmless; on Windows set `HF_HUB_DISABLE_SYMLINKS_WARNING=1`. |
| **10** | Ollama stopped working after changing environment variables | Misconfigured environment settings | Reset variables with `[Environment]::SetEnvironmentVariable(...)` and restart Ollama. |
| **11** | No answer for minutes / very slow throughput (< 5 tps) | Running large model on CPU without GPU, or swapping | Use 1.5B model, `mode = "single"`, `context_window = 8192`; wait 30–90s for first load. |
| **12** | Lathe freezes or exits when started | Launched inside home directory (`~`) or `C:\WINDOWS\system32` | Lathe safety guard protects user files; `cd` into a project folder first. |
| **13** | Status bar shows `git: no-git` | Current directory is not a Git repository | Run `git init -b main` and make an initial commit to enable `/undo`. |
| **14** | `'lathe' is not recognized` / `command not found` | `uv` tool path is missing from shell `PATH` | Run `uv tool update-shell` and restart terminal/PowerShell. |
| **15** | `running scripts is disabled on this system` (Windows) | PowerShell execution policy restricts scripts | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` and answer `Y`. |
| **16** | `ModuleNotFoundError` (e.g. numpy or pydantic) | Corrupted virtual environment in tool cache | Reinstall tool cleanly: `uv tool install --force lathe-agent`. |
| **17** | PowerShell: `A positional parameter cannot be found` | Multi-line script pasted onto a single line | Run commands one line at a time in Windows PowerShell. |
| **18** | Lathe shows an older version string | Cached outdated wheel in `uv` cache | Run `uv tool install --force lathe-agent` and check `lathe --version`. |

---

### Diagnostic Health Checks

Always run `lathe doctor` first to pinpoint the exact failure point:

![Lathe Doctor Diagnostics](../../assets/manual/images/doctor.png)

```bash
lathe doctor
lathe config show
```

---

### Common Problems & Exact Fixes

#### 4.1 Global Config Warning in `lathe doctor`, Wrong Models in Banner, or `HF_TOKEN` Error After `lathe config init`
**Cause:** No global `lathe.toml` exists yet, `lathe models use` edited only `./lathe.toml` instead of the global file, or `lathe config init` was run and its default template was left unchanged (`lathe config init` sets `planner` to `backend = "hf"` which errors without `HF_TOKEN`, and sets `coder` to the sharded upstream Qwen 7B tag).

**Fix:** Configure your global config using **Path A** or **Path B** from Chapter 3:
- **Path A (16 GB+ RAM, Ollama already running):**
  ```bash
  lathe models preset qwen --global
  lathe config show
  ```
- **Path B (8 GB RAM / No GPU — write `~/.config/lathe/lathe.toml` by hand):**
  - **Windows (PowerShell):**
    ```powershell
    New-Item -ItemType Directory -Force -Path "$HOME\.config\lathe"
    notepad "$HOME\.config\lathe\lathe.toml"
    ```
    Paste the complete Path B configuration (with `base_url = "http://127.0.0.1:11434"` in every role), save (`Ctrl + S`), and run `lathe config show`.
  - **macOS / Linux:**
    ```bash
    mkdir -p ~/.config/lathe
    touch ~/.config/lathe/lathe.toml
    open -e ~/.config/lathe/lathe.toml   # on Linux: nano ~/.config/lathe/lathe.toml
    ```
    Paste the complete Path B configuration, save, and run `lathe config show` to confirm every role shows `backend=ollama`.

#### 4.2 "Agent Stopped: Failed to connect to Ollama at http://localhost:11434"
**Cause:** The Ollama background process is not active, or Windows networking failed to resolve `localhost` over IPv6.

**Fix:**
1. Open the Ollama app from your Applications folder (macOS) or Windows Start Menu. Wait 10 seconds.
2. Confirm the Ollama HTTP API responds:
- **Windows (PowerShell):**
  ```powershell
  curl.exe http://127.0.0.1:11434/api/tags
  ollama ps
  ollama list
  ```
  If connection issues persist on Windows, force IPv4 binding in your environment and add `base_url = "http://127.0.0.1:11434"` to every role in `$HOME\.config\lathe\lathe.toml`:
  ```powershell
  setx OLLAMA_HOST "127.0.0.1:11434"
  ```
  Close and reopen PowerShell, then run `lathe`.
- **macOS / Linux:**
  ```bash
  curl http://127.0.0.1:11434/api/tags
  ollama ps
  ollama list
  lathe doctor
  ```

#### 4.3 `ollama serve` says "Only one usage of each socket address is normally permitted"
**Cause:** You executed `ollama serve` while the Ollama desktop application or system service was already running in the background.

**Fix:** This message confirms that Ollama is **already running properly**! You do not need to run `ollama serve`. Leave Ollama running in the background and launch `lathe` directly.

#### 4.4 `lathe doctor` shows "Ollama Service: Warning — Not reachable"
**Cause:** The Ollama background service is not running.

**Fix:**
- **macOS:** Open Ollama from your `/Applications` folder. Confirm the llama icon appears in the top menu bar.
- **Windows:** Launch Ollama from the Windows Start menu. Confirm the llama icon appears in the system tray (bottom-right).
- **Linux:** Start the systemd unit:
  ```bash
  sudo systemctl start ollama
  systemctl status ollama --no-pager
  ```
*Tip:* Right-click the Ollama llama icon in your menu bar or system tray and enable **Start at login** so Ollama is always ready when your machine boots.

#### 4.5 "Error: Unknown model preset '<name>'"
**Cause:** Only four built-in presets exist in Lathe: `qwen`, `gemma`, `mixed`, and `lite`. Any other preset name raises this error.

**Fix:** For 16 GB+ RAM use a supported preset with Ollama running (Path A); for 8 GB RAM / no GPU configure your global `lathe.toml` by hand (Path B):
- **Windows (PowerShell) / macOS / Linux (16 GB+ RAM):**
  ```bash
  lathe models preset qwen --global
  ```

#### 4.6 Model Not Found / Not Pulled
**Cause:** `lathe.toml` references a model that has not yet been downloaded to local Ollama storage.

**Fix:** List installed models and pull the exact missing tag:
- **Windows (PowerShell) / macOS / Linux:**
  ```bash
  ollama list
  ollama pull hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M
  ollama pull hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M
  ollama pull nomic-embed-text
  ```

#### 4.7 "This tag is a sharded GGUF" when Pulling
**Cause:** The official `hf.co/Qwen/` repository distributes multi-part split GGUF files that Ollama cannot assemble.

**Fix:** Use the verified single-file quant from bartowski:
- **Windows (PowerShell) / macOS / Linux:**
  ```bash
  ollama pull hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M
  ```

#### 4.8 `HF_TOKEN` Shows Warning in `lathe doctor`
**Cause:** `HF_TOKEN` is not defined in your environment variables.

**Fix:** If you are using local Ollama models (`backend = "ollama"`), `HF_TOKEN` is **100% optional** and you can safely ignore this warning. Only set it if you choose `backend = "hf"` for remote planning:
- **Windows (PowerShell):**
  ```powershell
  setx HF_TOKEN "hf_your_real_token"
  ```
  *(Close and reopen PowerShell).*
- **macOS / Linux:**
  ```bash
  echo 'export HF_TOKEN="hf_your_real_token"' >> ~/.zshrc   # on Linux: ~/.bashrc
  source ~/.zshrc
  ```
> [!CAUTION]
> Never share, screenshot, or commit your `HF_TOKEN`. If accidentally exposed, revoke it immediately at [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens).

#### 4.9 "You are sending unauthenticated requests to the HF Hub" & Symlink Warnings
**Cause:** Harmless notices output by Hugging Face libraries when downloading local tokenizers or running on Windows filesystems without developer symlinks enabled.

**Fix:** These warnings do not affect operation. To silence the Windows symlink message:
- **Windows (PowerShell):**
  ```powershell
  setx HF_HUB_DISABLE_SYMLINKS_WARNING 1
  ```
  *(Close and reopen PowerShell).*

#### 4.10 Ollama Stopped Working After Changing Settings
**Cause:** Invalid environment flags (e.g. `OLLAMA_MAX_LOADED_MODELS` or incorrect memory limits) caused the Ollama server process to fail on launch.

**Fix:** Reset user environment variables and restart the Ollama app:
- **Windows (PowerShell):**
  ```powershell
  [Environment]::SetEnvironmentVariable("OLLAMA_MAX_LOADED_MODELS", $null, "User")
  [Environment]::SetEnvironmentVariable("OLLAMA_KEEP_ALIVE", $null, "User")
  [Environment]::SetEnvironmentVariable("OLLAMA_FLASH_ATTENTION", $null, "User")
  ```
  Quit Ollama from the system tray icon, relaunch Ollama from the Start Menu, and reopen PowerShell.
- **macOS:**
  ```bash
  launchctl unsetenv OLLAMA_KEEP_ALIVE
  launchctl unsetenv OLLAMA_FLASH_ATTENTION
  ```
  Quit Ollama from the top menu bar icon and relaunch it from `/Applications`.
- **Linux:**
  ```bash
  sudo systemctl revert ollama
  sudo systemctl restart ollama
  ```

#### 4.11 No Answer for Minutes / Very Slow Generation (< 5 tokens/sec)
**Cause:** Running a 7B+ model on a machine without sufficient RAM or GPU acceleration, forcing OS memory paging (disk swap), or Ollama is compiling layers on CPU for the first time.

**Fix:**
1. Check CPU load and model status in a secondary terminal:
   ```bash
   ollama ps
   ```
   On CPU, the very first generation can take 30–90 seconds while weights load into RAM. Subsequent tokens stream faster.
2. If throughput remains under 5 tokens/sec, switch your coder to the lightweight 1.5B model and enforce `mode = "single"` in `~/.config/lathe/lathe.toml`:
   ```toml
   [settings]
   mode = "single"

   [roles.coder]
   backend = "ollama"
   model = "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M"
   context_window = 8192
   ```
3. Close memory-intensive background apps (such as heavy web browsers or video editors).

#### 4.12 Lathe Freezes When Started (Home Directory or System32 Guard)
**Cause:** You launched `lathe` from your home directory (`~`, `C:\Users\<username>`) or `C:\WINDOWS\system32`.

**Fix:** Lathe enforces a strict safety guard preventing repository symbol indexing across personal or operating system directories. Always navigate into a dedicated project folder:
- **Windows (PowerShell):**
  ```powershell
  mkdir $HOME\lathe-playground
  cd $HOME\lathe-playground
  lathe
  ```
- **macOS / Linux:**
  ```bash
  mkdir -p ~/lathe-playground
  cd ~/lathe-playground
  lathe
  ```

#### 4.13 Status Bar Shows "git: no-git"
**Cause:** The current folder is not a Git repository. Git shadow checkpoints and the `/undo` command are disabled.

**Fix:** Initialize a Git repository in your project directory:
- **Windows (PowerShell) / macOS / Linux:**
  ```bash
  git init -b main
  git add .
  git -c user.name="Developer" -c user.email="dev@example.com" commit -m "initial commit"
  lathe
  ```

#### 4.14 "lathe is not recognized" / "command not found"
**Cause:** The directory where `uv tool` installed the `lathe` executable is not in your current shell's `PATH`.

**Fix:** Update your shell profile and restart your terminal:
- **Windows (PowerShell):**
  ```powershell
  uv tool update-shell
  ```
  *(Close and reopen PowerShell).*
- **macOS / Linux:**
  ```bash
  uv tool update-shell
  ```
  *(Close and reopen your Terminal).*

#### 4.15 "running scripts is disabled on this system" (Windows)
**Cause:** Windows PowerShell prevents executing downloaded scripts under the default `Restricted` execution policy.

**Fix:** Set your user execution policy to `RemoteSigned`:
- **Windows (PowerShell):**
  ```powershell
  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
  ```
  Type `Y` and press `Enter`. Then rerun your installation command.

#### 4.16 `ModuleNotFoundError` (e.g. numpy or pydantic)
**Cause:** A corrupted tool environment or mismatched Python installation in the `uv` cache.

**Fix:** Recreate the isolated Lathe environment from scratch:
- **Windows (PowerShell) / macOS / Linux:**
  ```bash
  uv tool install --force git+https://github.com/AdityaSurse/lathe
  lathe --version
  ```

#### 4.17 PowerShell Error "A positional parameter cannot be found"
**Cause:** Multiple PowerShell commands were pasted simultaneously on a single line, or a multi-line Unix shell script was pasted into PowerShell.

**Fix:** Run commands **one line at a time** in PowerShell, or join distinct commands using a semicolon (`;`):
```powershell
# Correct syntax:
New-Item -ItemType Directory -Force -Path "$HOME\lathe-playground" ; Set-Location "$HOME\lathe-playground"
```

#### 4.18 Lathe Shows an Old Version (e.g. v1.0.0)
**Cause:** Your local tool environment has an older release cached.

**Fix:** Upgrade to the latest build from the repository:
- **Windows (PowerShell) / macOS / Linux:**
  ```bash
  uv tool install --force git+https://github.com/AdityaSurse/lathe
  lathe --version
  ```

---

### Still Stuck? Diagnostic Support

If you have tried the steps above and Lathe is still unable to run or answer:

> [!TIP]
> **Reporting an Issue:**
> 1. Run the two core diagnostic commands:
>    ```bash
>    lathe doctor
>    lathe config show
>    ```
> 2. Take a screenshot or copy the terminal output. **Ensure any sensitive API tokens or paths are obscured or masked.**
> 3. Open an issue on GitHub: [github.com/AdityaSurse/lathe/issues](https://github.com/AdityaSurse/lathe/issues) describing your OS version, available RAM, and the diagnostics output.

---

---

## 5. Quick Start: First Session in 5 Minutes

Navigate to any existing code repository or create a clean testing folder:

```bash
mkdir demo-app && cd demo-app
git init
echo "# Demo Application" > README.md
git add README.md && git commit -m "Initial commit"
```

### 1. Launch the Lathe REPL
Run plain `lathe` in your terminal:
```bash
lathe
```
Lathe presents the interactive welcome banner with active models, routing mode, and token limits:

![Lathe REPL Banner](../../assets/manual/images/repl_banner.png)

### 2. Inspect Available Slash Commands
Type `/help` to view all built-in commands:
```text
lathe> /help
```

![Slash Help Command Output](../../assets/manual/images/slash_help.png)

### 3. Ask a Question or Instruct the Agent
Instruct Lathe to generate a new utility module:
```text
lathe> Create a calculator module in src/calc.py with add, subtract, multiply, divide, and full docstrings.
```
Lathe will:
1. Classify the task (routed: `simple` → Single mode).
2. Create a Git shadow checkpoint (`#1 before write_file`).
3. Display an interactive authorization prompt before creating `src/calc.py`.
4. Prompt you to approve (`y`), deny (`n`), or always-allow (`a`).

### 4. Review Changes & Rollback
Type `/diff` to inspect the exact unified diff generated by Lathe:
```text
lathe> /diff
```

![Colored Diff](../../assets/manual/images/colored_diff.png)

If you wish to discard changes immediately, type:
```text
lathe> /undo
```
Lathe restores your working directory to the exact state captured in checkpoint `#1`.

---

## 6. Core Concepts

### Model Roles

Lathe breaks agentic problem-solving into four dedicated roles configured under `[roles]` in `lathe.toml`:

```
┌─────────────────────────────────────────────────────────────┐
│                          ROUTER                             │
│       Classifies intent: chat, simple, or complex           │
└──────────────┬──────────────────────────────┬───────────────┘
               │                              │
       (Simple Task)                   (Complex Task)
               ▼                              ▼
┌─────────────────────────────┐┌──────────────────────────────┐
│           CODER             ││           PLANNER            │
│  Atomic file edits, shell   ││ Decomposes task into steps,  │
│  execution, focused context ││ identifies risks & criteria  │
└─────────────────────────────┘└──────────────┬───────────────┘
                                              │
                                              ▼
                               ┌──────────────────────────────┐
                               │           REVIEWER           │
                               │ Verifies diff against rubric │
                               │ and executes test suite      │
                               └──────────────────────────────┘
```

1. **Planner (`roles.planner`)**: High-parameter reasoning model (default: `deepseek-ai/DeepSeek-R1` via Hugging Face Inference API). Formulates a multi-step Pydantic-validated plan specifying target files, dependencies, instructions, and acceptance criteria.
2. **Coder (`roles.coder`)**: Fast, accurate code generation model (default: `hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M` via Ollama). Operates on a focused per-step context to make atomic file modifications and execute commands.
3. **Reviewer (`roles.reviewer`)**: Quality assurance role (defaults to the Planner model if not explicitly configured). Evaluates code diffs and test results against strict rubrics after each step.
4. **Router (`roles.router`)**: Fast, lightweight model (default: `hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M` via Ollama). Classifies incoming tasks, performs context compaction summaries, drafts commit messages, and formats session titles.

### Execution Modes

- **`auto` (Default)**: Lathe uses fast heuristics and the router model to categorize prompts into:
  - `chat`: General questions or explanations (no mutation tools allowed).
  - `simple`: Single-file modifications executed directly by the Coder.
  - `complex`: Multi-file features or refactorings executed in Dual mode.
- **`single`**: Every prompt is executed directly by the Coder model in a single autonomous agent loop.
- **`dual`**: Every task is first passed to the Planner to generate an interactive checklist, executed step-by-step by the Coder, and verified by the Reviewer.

Switch modes on the fly using `/mode single`, `/mode dual`, or `/mode auto`.

### Tools, Permissions, and Checkpoints

- **Tools**: Autonomous capabilities exposed to models (reading files, atomic search-and-replace, directory trees, shell execution, AST mapping, and test execution).
- **Permission Engine**: Authorization barrier preventing unwanted mutations. Read operations are allowed automatically; file modifications and shell executions trigger interactive authorization boxes.
- **Git Checkpoints**: Automated, lightweight shadow Git commits created in `.git/refs/lathe/checkpoints/` before every mutating operation. Enables zero-risk undo and point-in-time recovery.

---

## 7. Feature Guide

### Interactive Terminal REPL

- **What it does**: A full-featured terminal interface powered by `prompt_toolkit` and `Rich`. Includes syntax highlighting, multiline editing, history persistence (`~/.config/lathe/history`), and `@file` tab completion.
- **When to use**: Primary development interface for interactive coding, exploratory refactoring, and conversation.
- **Exact Command**:
  ```bash
  lathe
  ```
- **Tips**:
  - Type `@` followed by filename characters to trigger live file path auto-completion.
  - Press `Alt+Enter` to insert a newline without submitting the prompt.
  - Use `/clear` to reset the terminal display while keeping conversation memory intact.

---

### One-Shot Task Execution

- **What it does**: Executes a task directly from the command line without opening the interactive REPL, streaming progress and exiting upon completion.
- **When to use**: Automated CI/CD pipelines, shell scripts, or quick one-liner code updates.
- **Exact Command**:
  ```bash
  lathe "Add a health check endpoint to src/api.py returning status 200"
  lathe --auto "Fix failing tests in tests/test_auth.py"
  lathe --yolo "Format all markdown files and update table of contents"
  ```
- **Tips**:
  - `--auto`: Auto-approves file modifications while still prompting for shell execution.
  - `--yolo`: Bypasses all confirmation prompts (dangerous commands remain strictly blocked by security filters).

---

### Dual-Model Orchestration

- **What it does**: Decomposes complex coding assignments into a structured Pydantic plan `{goal, steps, risks}`. Displays an interactive checklist where the user can approve (`y`), reject (`n`), or edit (`e`) the plan in `$EDITOR` before execution begins.
- **When to use**: Architectural refactorings, new feature implementations spanning multiple files, or migration tasks.
- **Exact Command**:
  ```bash
  lathe --dual "Refactor database access from sqlite3 to SQLAlchemy async sessions"
  ```
  *(Or in REPL: `/mode dual`)*

![Plan Checklist](../../assets/manual/images/plan_checklist.png)

- **Tips**:
  - After each step, the Planner inspects the output and can dynamically revise, insert, or reorder subsequent steps.
  - Each step is executed with a focused context containing only the relevant files and summaries of previous milestones, preventing context window saturation.

---

### Automated Code Reviewer & Retry Loop

- **What it does**: After each step executed by the Coder, the Reviewer evaluates the unified diff and test suite output against five criteria:
  1. Correctness and alignment with step goals.
  2. Adherence to `done_when` criteria.
  3. Absence of unrelated or accidental changes.
  4. Absence of hardcoded API keys or secrets.
  5. Test suite execution passes.
- **When to use**: Dual mode automatically invokes the reviewer after every step. In single mode, enable self-check with `settings.self_check = true`.
- **Badge Outputs**:
  - `[ APPROVED ]` (Green): Step passed rubric; proceeds to next step.
  - `[ REVISE ]` (Yellow): Issues discovered; feedback is fed back to the Coder for up to 2 automatic retries.

![Review Panel](../../assets/manual/images/review_panel.png)

- **Tips**:
  - If tests fail, the Reviewer strictly enforces `REVISE`, preventing broken code from advancing.
  - If retries are exhausted, Lathe prompts you to keep the step, roll back via checkpoint, or take over manually.

---

### Intelligent Task Router

- **What it does**: Automatically analyzes your input and routes it to the optimal model and execution flow.
- **Routing Rules**:
  - **Chat**: User asks a conceptual question or explanation (`"Explain how async sessions work"`). Routed to Router or Coder model with read-only tools.
  - **Simple**: Single-file bug fix or minor edit (`"Fix typo in README"`). Routed to Single mode with Coder.
  - **Complex**: Multi-file refactoring or new module (`"Implement OAuth2 login with Google"`). Routed to Dual mode.
- **Exact Command**:
  Enabled by default when `settings.mode = "auto"`.
- **Tips**:
  - You can always override the router's decision by specifying `/mode single` or `/mode dual`.

---

### Workspace Tools

Lathe provides 14 deterministic workspace tools:

| Tool Name | Risk Level | Description |
| :--- | :--- | :--- |
| `read_file` | Read | Read file contents with line numbers and line range windowing. |
| `write_file` | Write | Create brand new files (fails if file already exists). |
| `edit_file` | Write | Perform atomic search-and-replace patches using surrounding context lines. |
| `list_dir` | Read | Render directory tree hierarchy up to a configured depth. |
| `glob` | Read | Locate files matching glob patterns (`src/**/*.py`) ignoring ignored directories. |
| `grep_search` | Read | High-speed regex and text search across files with context lines. |
| `semantic_search` | Read | Vector embedding search finding relevant code chunks by concept. |
| `run_shell` | Shell | Execute shell commands in the project root with timeout safety. |
| `run_tests` | Shell | Auto-detect and execute project test suite (pytest, cargo, npm, go, make). |
| `git_status` | Read | Inspect modified, staged, and untracked files in the workspace. |
| `git_diff` | Read | View unified diffs of working tree modifications. |
| `git_commit` | Write | Create conventional commits with verified task messages. |
| `git_log` | Read | View recent commit history, authors, and hashes. |
| `echo` | Read | Test connectivity and argument echoing. |

---

### Permission Engine & Always-Allow Rules

- **What it does**: Protects your system from unauthorized file writes and shell execution.
- **Authorization Options**:
  - `[y]es`: Approve this specific operation once.
  - `[n]o`: Deny this specific operation (tells model it was rejected).
  - `[a]lways`: Automatically allow operations matching this pattern for the rest of the project (saved to `.lathe/permissions.json`).
  - `[e]dit`: Edit the command string before execution.
  - `[d]eny with message`: Deny and send explanatory feedback to the model.

![Permission Prompt](../../assets/manual/images/permission_prompt.png)

- **Tips**:
  - Always-allowed rules are stored locally in `.lathe/permissions.json` (e.g. `pytest*`, `ruff*`).
  - Never grants access outside the workspace root; directory traversal sequences (`../`) are rejected immediately.

---

### Git Checkpoints & Instant Undo

- **What it does**: Lathe creates an isolated shadow Git commit before every mutating operation.
- **Commands**:
  - `/diff`: Show unified diff of all changes made in the current session.
  - `/undo`: Revert the most recent modification.
  - `/checkpoints`: List all checkpoints created with timestamps and changed files.
  - `/restore <n>`: Restore the working directory to exact checkpoint `#n`.
- **Tips**:
  - Checkpoints do not clutter your standard Git branch history; they live in `.git/refs/lathe/checkpoints/`.

---

### Tree-Sitter Repository Symbol Map

- **What it does**: Uses Tree-sitter AST parsers to construct a high-density map of classes, methods, functions, and signatures across the repository within a strict token budget.
- **When to use**: Gives models global awareness of repository architecture without loading entire files into context.
- **Exact Command**:
  ```bash
  lathe map --budget 2048
  ```

![Repository Symbol Map](../../assets/manual/images/map.png)

- **Tips**:
  - Automatically indexes Python, JavaScript, TypeScript, Rust, Go, C, C++, and Java files.
  - Respects `.gitignore` and `.latheignore`.

---

### Semantic Code Vector Indexing & Search

- **What it does**: Builds an incremental vector embedding index of repository code chunks in `.lathe/index/` using Ollama (`nomic-embed-text`) or Sentence Transformers.
- **Exact Commands**:
  ```bash
  lathe index          # Incrementally index modified files
  lathe index -r       # Rebuild index from scratch
  lathe index -s       # Display index statistics
  ```
- **Tips**:
  - Use `semantic_search` when you know *what* the code does conceptually but do not know variable or function names.

---

### Context Budget Allocation & Automatic Compaction

- **What it does**: Accurately counts tokens using Hugging Face tokenizers with fallback to `len/3.5`. Divides context into configurable shares (system prompt, repo map, pinned files, conversation, reply reserve).
- **Compaction Trigger**: When total token usage exceeds 75% of context window capacity:
  1. Older tool call outputs are compacted into one-line summaries.
  2. Old conversation turns are summarized by the Router model into a concise session digest.
  3. The user's original task and the latest 4 turns are preserved verbatim.
- **Commands**:
  - `/tokens`: Display current token budget allocation bar chart.
  - `/compact`: Force immediate context compaction.

![Context Budget Bar Chart](../../assets/manual/images/tokens.png)

---

### Session Persistence & Resumption

- **What it does**: Every Lathe session is automatically persisted to `.lathe/sessions/<id>/` containing complete message history, plan state, checkpoints, and telemetry.
- **Exact Commands**:
  ```bash
  lathe --continue     # Continue the most recent session
  lathe --resume       # Pick a previous session from an interactive list
  ```
- **Tips**:
  - Use `/stats` to view token consumption, latency, and throughput per model role:

![Session Telemetry Stats](../../assets/manual/images/stats.png)

---

### LATHE.md Project Memory

- **What it does**: Project-level memory file (similar to `CLAUDE.md`) auto-loaded into the system prompt for every request.
- **Locations**:
  - Local: `./LATHE.md` at repository root.
  - Global: `~/.config/lathe/LATHE.md` for user-wide preferences.
- **Commands**:
  - `/init`: Explores your repository and writes a structured `LATHE.md` with build commands, test patterns, and style conventions.
  - `/remember <fact>`: Appends a new fact or preference to `LATHE.md` under `## Notes`.

---

### Custom Slash Commands

- **What it does**: Extend Lathe by creating Markdown files in `.lathe/commands/<name>.md`.
- **Example**:
  Create `.lathe/commands/review-pr.md`:
  ```markdown
  ---
  description: Review PR branch against main
  ---
  Inspect git diff main...HEAD. Verify code matches project conventions in LATHE.md, ensure unit tests exist, and check for security flaws.
  ```
- **Usage**:
  Type `/review-pr` in the REPL. Use `$ARGS` in command templates to pass dynamic command-line arguments.

---

### Model Management

Search, pull, probe, and select models directly from the CLI:

```bash
lathe models search "qwen2.5-coder"   # Search Hugging Face GGUF repositories
lathe models pull "hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M"
lathe models probe "qwen2.5-coder:7b" # Probe tool calling and context capabilities
lathe models list                     # List local Ollama models and RAM requirements
lathe models use "qwen2.5-coder:7b"   # Set model as active coder in lathe.toml
```

![Model Search Results](../../assets/manual/images/models_search.png)

---

### Model Merging with mergekit

- **What it does**: Interactive wizard to combine two open-source LLM checkpoints into a hybrid model using `mergekit`.
- **Merge Methods**:
  - **SLERP**: Spherical Linear Interpolation for blending two models along geometric arcs.
  - **TIES**: Trims redundant task vectors and resolves sign interference.
  - **DARE-TIES**: Drop And REscale with interference resolution.
  - **Linear**: Weighted parameter averaging.
- **Commands**:
  ```bash
  lathe merge                 # Run interactive merge wizard
  lathe merge qwen-coder      # Merge using specific target directory name
  lathe merge --preset        # Start-small preset (Qwen2.5 1.5B Coder + Instruct)
  lathe merge --colab         # Export ready Google Colab notebook (.ipynb)
  lathe merge push <name>     # Upload merged weights to Hugging Face Hub
  ```

---

### GGUF Conversion & Ollama Integration

- **What it does**: Converts merged safetensors into quantized GGUF format using `llama.cpp`, generates an Ollama `Modelfile` with the correct chat template, registers it with `ollama create`, and runs capability probes.
- **Exact Command**:
  ```bash
  lathe merge gguf <name> --quant Q4_K_M
  ```

---

### Lathe Mini-Bench Evaluation Suite

- **What it does**: Built-in evaluation harness consisting of 30 isolated coding tasks (Python algorithms, C memory management, and tool calling) evaluated inside the sandbox.
- **Exact Command**:
  ```bash
  lathe bench                 # Run benchmark across candidate models
  lathe bench modelA modelB   # Compare specific models
  lathe bench --limit 5       # Run quick evaluation on 5 tasks
  ```

![Mini-Bench Evaluation Table](../../assets/manual/images/bench_table.png)

---

### Model Context Protocol (MCP) Client

- **What it does**: Connects Lathe to external MCP tool servers configured in `lathe.toml`.
- **Enable via CLI**:
  ```bash
  lathe --mcp
  ```
- **Configuration** in `lathe.toml`:
  ```toml
  [mcp]
  enabled = true

  [mcp.servers.filesystem]
  command = "npx"
  args = ["-y", "@modelcontextprotocol/server-filesystem", "/path/to/allowed/dir"]
  ```

---

## 8. Complete CLI Command Reference

### Root CLI Options (`lathe [OPTIONS] [COMMAND]`)

| Flag / Option | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `--version`, `-v` | Flag | `False` | Display Lathe package version and exit. |
| `--auto` | Flag | `False` | Auto-approve file writes; still prompt for shell execution. |
| `--yolo` | Flag | `False` | Approve all operations automatically (dangerous commands blocked). |
| `--dual` | Flag | `False` | Force Dual mode (Planner decomposes plan, Coder executes). |
| `--resume`, `-r` | Flag | `False` | Select and resume a previous session from interactive list. |
| `--continue`, `-c` | Flag | `False` | Resume the most recent session immediately. |
| `--mcp` | Flag | `False` | Enable Model Context Protocol (MCP) servers from lathe.toml. |
| `--help`, `-h` | Flag | `False` | Show CLI help message and exit. |

---

### Subcommands

#### `lathe doctor`
Run diagnostics checking Python version, Git executable, Ollama runtime, local models, and HF token.
```bash
lathe doctor
```

#### `lathe ask [PROMPT]`
Stream a completion for a prompt using Rich Markdown, measuring latency and tokens/sec.
```bash
lathe ask "Write a Python quicksort function" --role coder
lathe ask "Compare SLERP vs TIES merging" --role planner
```

#### `lathe map`
Print repository symbol map hierarchy and AST definitions.
```bash
lathe map [--budget 2048]
```

#### `lathe index`
Build or refresh semantic code vector index.
```bash
lathe index                  # Incremental update
lathe index --rebuild, -r    # Rebuild from scratch
lathe index --stats, -s      # Display index metrics
```

#### `lathe tools [NAME]` (Alias: `lathe tool`)
List all registered tools or inspect JSON schema and parameters for a specific tool.
```bash
lathe tools
lathe tool edit_file
```

#### `lathe bench [MODELS...]`
Run the Lathe mini-bench evaluation suite across models or presets.
```bash
lathe bench
lathe bench --preset gemma --preset qwen
lathe bench qwen2.5-coder:7b lathe-merged
lathe bench --limit 10 --output-dir ./bench/results
```

#### `lathe config`
Inspect and manage configuration files.
```bash
lathe config init                 # Prompt to initialize global (~/.config/lathe/lathe.toml) or ./lathe.toml template
lathe config init --preset gemma  # Initialize with Google Gemma preset (--path to choose file)
lathe config path                 # Print paths of global and project lathe.toml
lathe config show                 # Display active merged TOML configuration
lathe config get <KEY>            # Read value (e.g. lathe config get settings.mode)
lathe config set <KEY> <VAL>      # Write value (e.g. lathe config set settings.mode dual)
```

#### `lathe models`
Inspect and configure local, remote, and preset models.
```bash
lathe models presets         # List available presets (qwen, gemma, mixed, lite) with pull status
lathe models preset <NAME>   # Pull models for preset (with Ollama running) and apply to ./lathe.toml (add --global for ~/.config/lathe/lathe.toml)
lathe models search <QUERY>  # Search GGUF repositories on Hugging Face Hub
lathe models pull <REPO_ID>  # Download and register model in Ollama
lathe models list            # Show local Ollama models with RAM estimates
lathe models probe <MODEL>   # Test model tool calling and JSON capabilities
lathe models use <ROLE> <MODEL>           # Set model for role in ./lathe.toml (add --global for global config)
```

#### `lathe merge`
Interactive model merging wizard powered by mergekit.
```bash
lathe merge                  # Interactive merge wizard
lathe merge qwen-1.5b        # Run start-small preset (Qwen 1.5B Coder + Instruct)
lathe merge <NAME>           # Name merge output directory
lathe merge --preset         # Use start-small preset
lathe merge --colab          # Generate Google Colab notebook (.ipynb)
lathe merge push <NAME>      # Upload merges/<NAME> to Hugging Face Hub
lathe merge gguf <NAME>      # Convert to GGUF, quantize, and import into Ollama
```

---

## 9. Complete Slash Command Reference

All slash commands available inside the interactive REPL:

| Command | Arguments | Description | Example |
| :--- | :--- | :--- | :--- |
| `/help` | None | Display table of all available slash commands and usage. | `/help` |
| `/init` | `[--force]` | Explore repository and generate initial `LATHE.md`. | `/init --force` |
| `/remember` | `<fact>` | Append project rule or preference to `LATHE.md` under `## Notes`. | `/remember Always use pytest for testing` |
| `/model` | `<role> <id>` | Switch model for role (`coder`, `planner`, `router`, `reviewer`). | `/model coder qwen2.5-coder:7b` |
| `/mode` | `single\|dual\|auto` | Switch active execution mode. | `/mode dual` |
| `/stats` | None | Show per-role call counts, latency, and tokens/sec metrics. | `/stats` |
| `/tokens` | None | Display token usage breakdown and colored budget bar chart. | `/tokens` |
| `/compact` | None | Force conversation compaction to reclaim token budget. | `/compact` |
| `/diff` | None | Display unified diff of all modifications made in session. | `/diff` |
| `/undo` | None | Restore workspace to the checkpoint taken before last action. | `/undo` |
| `/checkpoints` | None | List all session checkpoints with timestamps and changed files. | `/checkpoints` |
| `/restore` | `<number>` | Revert workspace to specific checkpoint number. | `/restore 2` |
| `/clear` | None | Clear terminal screen while preserving session context. | `/clear` |
| `/exit` | None | Gracefully exit Lathe REPL session (Ctrl+D). | `/exit` |

---

## 10. Configuration Reference (lathe.toml)

Lathe uses a two-level TOML configuration architecture:
1. **Global Configuration**: `~/.config/lathe/lathe.toml` (applies to all projects).
2. **Project Configuration**: `./lathe.toml` (overrides global configuration for current project).

> [!CAUTION]
> **Secret Isolation**: Secrets such as `HF_TOKEN` must **NEVER** be stored in `lathe.toml`. Lathe strictly forbids secret keys in configuration files and will raise a `ConfigError` upon load. Store secrets in environment variables or `.env`.

### Configuration Schema

#### `[settings]` Table
| Key | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `mode` | `str` | `"auto"` | Execution mode: `"auto"` (routed), `"single"`, or `"dual"`. |
| `max_agent_steps` | `int` | `25` | Maximum autonomous tool execution steps per request. |
| `repomap_token_budget` | `int` | `2048` | Maximum token budget allocated to repository symbol map. |
| `auto_approve_reads` | `bool` | `true` | Automatically allow read-only tools without prompting. |
| `blocked_commands` | `list[str]` | `["rm -rf /", ...]` | Shell command substrings forbidden by safety policy. |
| `theme` | `str` | `"lathe-dark"` | Terminal color theme palette. |
| `self_check` | `bool` | `false` | Enable automatic post-task test verification in single mode. |

#### `[roles.<role>]` Table (`planner`, `coder`, `reviewer`, `router`)
| Key | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `backend` | `str` | *Varies* | Backend provider: `"ollama"`, `"hf"`, or `"openai_compat"`. |
| `model` | `str` | *Varies* | Model identifier or Hugging Face repository string. |
| `temperature` | `float` | `0.2` | Generation temperature (`0.0` for deterministic tasks). |
| `max_tokens` | `int` | `4096` | Maximum generation tokens per turn. |
| `context_window` | `int` | `32768` | Model context window limit in tokens. |
| `base_url` | `str \| null` | `null` | Custom API base URL (e.g. `http://localhost:11434/v1`). |
| `provider` | `str` | `"auto"` | Hugging Face inference provider (`"auto"`, `"together"`, etc.). |
| `supports_tools` | `bool` | `true` | Whether backend supports native tool calling. |

#### `[embeddings]` Table
| Key | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `provider` | `str` | `"ollama"` | Embedding provider: `"ollama"`, `"sentence-transformers"`, `"hf"`. |
| `model` | `str` | `"nomic-embed-text"` | Vector embedding model identifier. |
| `base_url` | `str \| null` | `null` | Custom embedding API endpoint URL. |

#### `[project]` Table
| Key | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `test_command` | `str \| null` | `null` | Custom command to run test suite (e.g. `"pytest tests/unit"`). |

#### `[mcp]` Table
| Key | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `enabled` | `bool` | `false` | Enable Model Context Protocol server tool loading. |
| `servers.<name>` | `table` | `{}` | MCP server definitions with `command`, `args`, and `env`. |

---

### Full Example `lathe.toml`

```toml
# Lathe Configuration File
# Note: Secrets (HF_TOKEN) must NEVER be placed in this file; use environment variables or .env.

[settings]
mode = "auto"                  # "auto", "single", or "dual"
max_agent_steps = 25           # Guard against infinite loops
repomap_token_budget = 2048    # Tokens reserved for AST tree
auto_approve_reads = true      # Read tools require no prompt
theme = "lathe-dark"           # Rich terminal palette
self_check = true              # Verify tests after completion

blocked_commands = [
    "rm -rf /",
    "rm -rf ~",
    "git reset --hard",
    "mkfs",
    "dd if="
]

[roles.planner]
backend = "hf"
model = "deepseek-ai/DeepSeek-R1"
temperature = 0.6
max_tokens = 8192
context_window = 65536

[roles.coder]
backend = "ollama"
model = "hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M"
temperature = 0.2
max_tokens = 4096
context_window = 32768

[roles.router]
backend = "ollama"
model = "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M"
temperature = 0.0
max_tokens = 1024
context_window = 8192

[embeddings]
provider = "ollama"
model = "nomic-embed-text"

[project]
test_command = "pytest tests/ -v"

[mcp]
enabled = false
```

#### Google Gemma Preset `lathe.toml`
When switched to the Gemma preset (`lathe models preset gemma` or `lathe config init --preset gemma`), the `[roles]` section is automatically configured as follows:

```toml
[settings]
mode = "auto"

[roles.planner]
backend = "ollama"
model = "gemma4:e4b"
temperature = 0.6
max_tokens = 4096
context_window = 32768

[roles.coder]
backend = "ollama"
model = "gemma4:e4b"
temperature = 0.2
max_tokens = 4096
context_window = 32768

[roles.router]
backend = "ollama"
model = "gemma4:e2b"
temperature = 0.0
max_tokens = 1024
context_window = 32768
```

---

## 11. Choosing & Sizing Models

### Hardware Tiers & Sizing

#### 8 GB RAM (MacBook Air M1/M2/M3 / Standard Laptops)
- **Configuration**: Single mode with `Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M`.
- **Memory Footprint**: ~1.2 GB unified memory.
- **Planner**: Set `roles.planner.backend = "hf"` with a free Hugging Face API key so deep planning runs in cloud inference without consuming local RAM.

#### 16 GB RAM (MacBook Pro / Standard Dev Laptops) — *Recommended*
- **Configuration**: Auto mode.
  - Coder: `Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M` (~4.8 GB).
  - Router: `Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M` (~1.2 GB).
  - Planner: `DeepSeek-R1` via Hugging Face Serverless API or local 7B reasoning quant.
- **Memory Footprint**: ~6.0 GB total, leaving 10 GB for IDE and compilers.

#### 32 GB – 64 GB+ RAM (Mac Studio, Workstations, Multi-GPU)
- **Configuration**: 100% Offline Local Dual Mode.
  - Coder: `Qwen2.5-Coder-14B` or `32B` (`Q4_K_M` ~19 GB).
  - Planner: `DeepSeek-R1-Distill-Qwen-14B-GGUF` (~9 GB).
  - Router: `Qwen2.5-Coder-1.5B` (~1.2 GB).

---

### The "Sharded GGUF" Issue & How to Avoid It

> [!WARNING]
> **Sharded GGUF Repositories**: When browsing Hugging Face, some GGUF repositories split weights into multiple chunks (e.g. `model-00001-of-00004.gguf`). Ollama cannot directly pull or assemble sharded GGUF repositories via `hf.co/...` URL syntax, leading to `404 Not Found` or corrupt model errors.

**How to avoid it**:
Always select repositories that provide **single-file quantizations** up to 14B parameters. Repositories maintained by `bartowski` or official `Qwen` releases provide unified single-file GGUFs:
- ✅ **Recommended**: `hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M`
- ✅ **Recommended**: `hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M`
- ❌ **Avoid**: Multi-file split GGUFs (`*-00001-of-*.gguf`)

---

---

## 12. Using Google Gemma

Lathe provides native first-class support for Google Gemma models (`gemma4:e2b`, `gemma4:e4b`) alongside Qwen. With the built-in preset system, switching your entire developer environment between Qwen and Gemma takes a single command.

![Lathe Model Presets](../../assets/manual/images/models_presets.png)

### Why Gemma?
- **Open Weights from Google**: State-of-the-art reasoning and code comprehension built on Google DeepMind research.
- **Permissive Open License**: Open weights allowing commercial and local development without cloud telemetry.
- **Native Ollama Integration**: Fully supported in Ollama with optimized quantization, native tool calling, and high tokens/sec generation on Apple Silicon and modern x86 GPUs.
- **Exceptional Efficiency**: Gemma 2B and 4B offer remarkable coding ability at small parameter sizes, running smoothly on laptops with limited unified RAM.

---

### Model Sizes & Memory Footprint

| Gemma Model | Parameter Count | Quantization | RAM / VRAM Usage | Lathe Role Recommendation |
| :--- | :--- | :--- | :--- | :--- |
| **`gemma4:e2b`** | 2 Billion | 4-bit (`Q4_K_M`) | **~4.6 GB – 7.5 GB** | **Router & Fast Chat** (instant routing, commit summaries) |
| **`gemma4:e4b`** | 4 Billion | 4-bit (`Q4_K_M`) | **~6.6 GB – 9.5 GB** | **Coder & Planner** (structured coding, test authoring) |
| **`gemma4:e9b`** | 9 Billion | 4-bit (`Q4_K_M`) | **~12.5 GB – 16 GB** | **High-Capacity Coder & Planner** (for 32 GB+ workstations) |

---

### Hardware Sizing Guidance

- **8 GB RAM (MacBook Air M1/M2/M3 / Standard Laptops)**:
  - Run `gemma4:e2b` as the primary coder and router. Gemma 2B fits comfortably in memory while leaving sufficient headroom for the OS and editors.
- **16 GB RAM (MacBook Pro / Developer Laptops)**:
  - Run the complete **`gemma` preset**: `gemma4:e4b` as the coder and planner, with `gemma4:e2b` as the high-speed router. Memory stays well under 10 GB, leaving ample room for compilers and browser tabs.
- **32 GB+ RAM (Mac Studio / Multi-GPU Workstations)**:
  - Run full-precision or larger Gemma variants (`gemma4:e9b`) or the **`mixed` preset** combining DeepSeek-R1 reasoning with Gemma routing.

---

### Preset Comparison: Qwen vs Gemma vs Mixed vs Lite

Lathe defines four curated presets in `src/lathe/models/presets.py`:

| Metric / Capability | `qwen` Preset (Default) | `gemma` Preset (Google) | `mixed` Preset (Hybrid) | `lite` Preset (8 GB / CPU) |
| :--- | :--- | :--- | :--- | :--- |
| **Execution Mode** | `auto` | `auto` | `auto` | `single` |
| **Coder Model** | `Qwen2.5-Coder-7B-Instruct` | `gemma4:e4b` | `Qwen2.5-Coder-7B-Instruct` | `Qwen2.5-Coder-1.5B-Instruct` |
| **Router Model** | `Qwen2.5-Coder-1.5B-Instruct` | `gemma4:e2b` | `gemma4:e2b` | `Qwen2.5-Coder-1.5B-Instruct` |
| **Planner / Reviewer** | `DeepSeek-R1-Distill-Qwen-7B` | `gemma4:e4b` | `DeepSeek-R1-Distill-Qwen-7B` | `gemma4:e2b` |
| **Context Window** | `32,768` (router `8,192`) | `32,768` | `32,768` | `8,192` |
| **RAM Footprint** | ~6.0 GB | ~6.8 GB | ~6.2 GB | ~2.5 GB |
| **Target Hardware** | 16 GB+ RAM | 16 GB+ RAM | 16 GB+ RAM | 8 GB RAM / No-GPU Laptops |

---

### Switching Presets in Lathe

Lathe makes switching between model families instantaneous:

#### 1. Inspect Available Presets
```bash
lathe models presets
```
Displays all configured presets and indicates which weights are already cached in Ollama.

#### 2. Switch to Google Gemma
```bash
lathe models preset gemma
```
This automatically:
1. Pulls `gemma4:e4b` and `gemma4:e2b` from Ollama if they are not already installed.
2. Updates `.lathe/lathe.toml` with the Gemma roles.
3. Configures temperature (0.2 for coder, 0.6 for planner) and context window (32,768).

You can also initialize a new project with Gemma directly:
```bash
lathe config init --preset gemma
```

#### 3. Switch Back to Qwen
```bash
lathe models preset qwen
```

#### 4. Interactive Gemma Session
![Gemma Session](../../assets/manual/images/gemma_session.png)

---

### Gemma Architecture & Compatibility Features

Lathe includes built-in compatibility adaptations specifically tuned for Gemma:

1. **Automatic System-Role Fallback**: Some Gemma prompt templates do not support the `"system"` role natively in Ollama. If an Ollama call rejects the system role, Lathe's `format_messages_with_system_fallback()` automatically prepends the system prompt to the first user message:
   ```
   [System Guidelines]
   <System Prompt>

   [User Request]
   <User Message>
   ```
2. **Thinking / Reasoning Block Stripping**: Gemma variants that output chain-of-thought blocks (`<think>...</think>` or `<thought>...</thought>`) before generating JSON plans are automatically cleaned by Lathe's `strip_thinking_blocks()` filter before Pydantic schema validation.
3. **Per-Family Context & Temperature**: Gemma models run at temperature `0.2` for the coder role (ensuring deterministic syntax) and `0.6` for the planner role, with a native 32,768 token context window.

---

## 13. Safety, Threat Model & Blocked Commands

### What Lathe Will NEVER Do
1. **Never send telemetry**: Lathe transmits zero telemetry, code samples, or analytics to any remote server.
2. **Never leak secrets**: TOML configuration files strictly reject tokens or keys. Code scrubbers mask credentials in UI outputs.
3. **Never escape workspace**: Tool operations are strictly sandboxed within the project workspace root directory.
4. **Never execute destructive commands without warning**: Commands matching dangerous patterns are permanently blocked.

### Hard Blocklist

Lathe enforces an immutable security blocklist that rejects commands even if `--yolo` is specified:

```python
FORBIDDEN_PATTERNS = [
    r"\brm\s+-(?:r|f|rf|fr)\s+(?:/|~|\$HOME)\b",  # Recursive root/home deletion
    r"\bmkfs\b",  # Filesystem formatting
    r"\bdd\s+if=.*of=/dev/(?:sd|nvme|hd|vd)",  # Direct block device overwrites
    r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;",  # Shell fork bombs
    r"\b(?:bash|sh|zsh)\s+-i\s+>&",  # Reverse shells
    r"\bchmod\s+-[rR]\s+777\s+/\b",  # Global permissions wipe
    r"\bgit\s+reset\s+--hard\b",  # Destructive unstaged git wipe
]
```

### Checkpoint Undo Guarantee

Every write operation creates a Git shadow commit before applying changes. If a model generates malformed code or breaks project structure:
1. Type `/undo` to revert the last action.
2. Or run `/checkpoints` to view all saved restore points and `/restore <n>` to roll back to any point in time.



---

## 14. Frequently Asked Questions (FAQ)

### Q: Does Lathe require an active internet connection?
**A**: No. If you use Ollama with local GGUF models (`Qwen2.5-Coder`), Lathe runs 100% offline with zero external network connectivity. Internet is only required if you explicitly choose the Hugging Face Serverless API backend (`backend = "hf"`).

### Q: Can Lathe edit multiple files at once?
**A**: Yes. In Dual Mode (`lathe --dual`), the Planner decomposes multi-file tasks into an ordered checklist, and the Coder applies atomic edits step-by-step.

### Q: How does Lathe prevent editing the wrong part of a file?
**A**: Lathe's `edit_file` tool requires surrounding context lines in the `old` block. If the context does not match uniquely, the patch is rejected without making partial modifications.

### Q: What is the difference between Single Mode and Dual Mode?
**A**: Single Mode uses one model for everything in a standard loop. Dual Mode splits planning and coding: a reasoning model constructs a verified plan, and a coding model executes each step with focused context and reviewer verification.

---

## 15. Keyboard Shortcuts

Available in the Lathe REPL:

| Shortcut | Action |
| :--- | :--- |
| `Enter` | Submit current prompt to Lathe. |
| `Alt+Enter` / `Esc Enter` | Insert newline without submitting. |
| `Tab` | Autocomplete slash commands and `@file` paths. |
| `@<filename>` | Trigger file auto-completion and pin file context. |
| `Ctrl+C` | Cancel ongoing LLM stream generation or command. |
| `Ctrl+D` | Exit Lathe session gracefully. |
| `Ctrl+L` | Clear terminal screen. |
| `Up` / `Down` Arrow | Navigate command and prompt history. |

---

## 16. Glossary of Terms

- **AST (Abstract Syntax Tree)**: Structural representation of source code parsed by Tree-sitter, used by Lathe to build the repository symbol map.
- **Compaction**: The process of summarizing older conversation turns and pruning tool outputs when context usage exceeds 75%.
- **DARE-TIES**: Model merging algorithm that drops redundant parameters and rescales remaining weights before resolving sign interference.
- **Dual-LLM Mode**: Orchestration strategy pairing a reasoning Planner with an implementation Coder.
- **GGUF**: Unified binary file format for storing quantized models for execution with `llama.cpp` and Ollama.
- **MCP (Model Context Protocol)**: Open standard for securely exposing tools, databases, and APIs to AI agents.
- **Quantization**: Compressing 16-bit floating-point weights into 4-bit (`Q4_K_M`) or 8-bit (`Q8_0`) representations to reduce RAM usage with minimal loss in accuracy.
- **SLERP (Spherical Linear Interpolation)**: Mathematical interpolation technique that blends two models along a high-dimensional spherical arc.
- **TIES**: Trimming, Resolving Interference, and Electing Sign — a model merging technique for combining task-specific checkpoints.

---

*Lathe User Manual · Version 1.0.0 · Generated with Playwright & VHS*
