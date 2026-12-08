"""Interactive first-time setup wizard (`lathe setup`) for macOS, Windows, and Linux."""

from __future__ import annotations

import asyncio
import os
import platform
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from lathe.config import get_global_config_path
from lathe.llm.ollama import OllamaClient
from lathe.llm.preflight import (
    PreflightSetupError,
    is_interactive,
    probe_ollama_tags_sync,
    resolve_ollama_base_url,
    start_ollama_daemon,
)
from lathe.llm.types import Message
from lathe.models.local import _models_match
from lathe.models.presets import ModelPreset, apply_preset_to_toml_file, get_preset
from lathe.models.probe import probe_model
from lathe.models.pull import pull_model_with_progress
from lathe.models.ram import format_bytes, get_total_ram_bytes

PRESET_DOWNLOAD_SIZES: dict[str, str] = {
    "lite": "~2.5 GB",
    "qwen": "~11 GB",
    "cloud": "N/A (cloud)",
}


@dataclass(frozen=True)
class HardwareInfo:
    """Detected host hardware summary used to recommend a model preset."""

    os_name: str
    arch: str
    total_ram_bytes: int | None
    total_ram_gb: float | None
    gpu_label: str
    has_gpu: bool


def get_ollama_install_command(platform_name: str | None = None) -> tuple[str, list[str] | str]:
    """Return human-readable install command and subprocess target for installing Ollama."""
    plat = (platform_name or sys.platform).lower()
    if plat == "darwin":
        cmd = "brew install --cask ollama"
        return (cmd, ["brew", "install", "--cask", "ollama"])
    if plat.startswith("win"):
        cmd = "winget install --id Ollama.Ollama -e"
        return (cmd, ["winget", "install", "--id", "Ollama.Ollama", "-e"])
    cmd = "curl -fsSL https://ollama.com/install.sh | sh"
    return (cmd, cmd)


def is_ollama_installed(platform_name: str | None = None) -> bool:
    """Check whether Ollama binary or desktop app appears installed."""
    if shutil.which("ollama") is not None:
        return True
    plat = (platform_name or sys.platform).lower()
    if plat == "darwin" and Path("/Applications/Ollama.app").exists():
        return True
    if plat.startswith("win"):
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        if local_app_data:
            exe = Path(local_app_data) / "Programs" / "Ollama" / "ollama app.exe"
            if exe.is_file():
                return True
    return False


def detect_hardware(
    platform_name: str | None = None,
    machine_arch: str | None = None,
    total_ram_fn: Callable[[], int | None] = get_total_ram_bytes,
    which_fn: Callable[[str], str | None] = shutil.which,
    run_fn: Callable[..., Any] = subprocess.run,
) -> HardwareInfo:
    """Detect OS, total RAM, and GPU capability (Apple Silicon, NVIDIA, or none detected)."""
    plat = (platform_name or sys.platform).lower()
    os_display = {"darwin": "macOS", "win32": "Windows"}.get(plat, platform.system() or "Linux")
    arch = (machine_arch or platform.machine() or "unknown").strip()

    ram_bytes = total_ram_fn()
    ram_gb = (ram_bytes / (1024**3)) if ram_bytes is not None else None

    gpu_label = "none detected"
    has_gpu = False

    if plat == "darwin":
        if "arm" in arch.lower() or "aarch64" in arch.lower():
            gpu_label = "Apple Silicon (Metal)"
            has_gpu = True
        else:
            try:
                res = run_fn(
                    ["sysctl", "-n", "machdep.cpu.brand_string"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=2.0,
                )
                if res.returncode == 0 and "apple" in (res.stdout or "").lower():
                    gpu_label = "Apple Silicon (Metal)"
                    has_gpu = True
            except Exception:
                pass
    elif which_fn("nvidia-smi") is not None:
        try:
            res = run_fn(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                capture_output=True,
                text=True,
                check=False,
                timeout=3.0,
            )
            first_line = (res.stdout or "").strip().splitlines()[0] if res.stdout else ""
            if res.returncode == 0 and first_line:
                gpu_label = f"NVIDIA ({first_line})"
                has_gpu = True
        except Exception:
            pass

    return HardwareInfo(
        os_name=os_display,
        arch=arch,
        total_ram_bytes=ram_bytes,
        total_ram_gb=ram_gb,
        gpu_label=gpu_label,
        has_gpu=has_gpu,
    )


def recommend_preset(hw: HardwareInfo) -> str:
    """Recommend 'lite' for <12 GB RAM or no GPU, and 'qwen' for 12+ GB with GPU."""
    if hw.total_ram_gb is None or hw.total_ram_gb < 12.0 or not hw.has_gpu:
        return "lite"
    return "qwen"


def _select_with_arrow_or_number(
    options: list[tuple[str, str]],
    default_index: int = 0,
    console: Console | None = None,
) -> str:
    """Interactive selector supporting arrow keys and number shortcuts (1/2/3)."""
    from prompt_toolkit.application import Application
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout import Layout
    from prompt_toolkit.layout.containers import Window
    from prompt_toolkit.layout.controls import FormattedTextControl

    state = {"idx": max(0, min(default_index, len(options) - 1))}
    kb = KeyBindings()

    @kb.add("up")
    @kb.add("k")
    def _up(event: Any) -> None:
        state["idx"] = (state["idx"] - 1) % len(options)

    @kb.add("down")
    @kb.add("j")
    def _down(event: Any) -> None:
        state["idx"] = (state["idx"] + 1) % len(options)

    for num_idx in range(len(options)):

        @kb.add(str(num_idx + 1))
        def _pick_num(event: Any, target: int = num_idx) -> None:
            state["idx"] = target
            event.app.exit(result=options[target][0])

    @kb.add("enter")
    def _accept(event: Any) -> None:
        event.app.exit(result=options[state["idx"]][0])

    @kb.add("c-c")
    @kb.add("escape")
    def _cancel(event: Any) -> None:
        event.app.exit(result="")

    def _render() -> list[tuple[str, str]]:
        fragments: list[tuple[str, str]] = [
            (
                "bold cyan",
                "Use ↑/↓ arrow keys + Enter, or press 1/2/3 to select:\n",
            )
        ]
        for idx, (_key, label) in enumerate(options):
            prefix = " > " if idx == state["idx"] else "   "
            style = "bold green" if idx == state["idx"] else ""
            fragments.append((style, f"{prefix}{idx + 1}. {label}\n"))
        return fragments

    app: Application[str] = Application(
        layout=Layout(Window(content=FormattedTextControl(_render))),
        key_bindings=kb,
        full_screen=False,
    )
    try:
        chosen = app.run()
    except Exception:
        # Fallback to numeric prompt
        import typer

        out_console = console or Console()
        for idx, (_key, label) in enumerate(options, 1):
            out_console.print(f"  [bold]{idx}[/bold]. {label}")
        raw = typer.prompt(
            f"Enter choice (1-{len(options)})", default=str(default_index + 1)
        ).strip()
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1][0]
        return options[default_index][0]

    if not chosen:
        raise PreflightSetupError("Setup cancelled by user.")
    return chosen


def choose_setup_preset(
    hw: HardwareInfo,
    console: Console,
    choice_fn: Callable[[list[tuple[str, str]], int], str] | None = None,
    interactive_override: bool | None = None,
) -> ModelPreset:
    """Display preset options with sizes and let user pick lite, qwen, or inspect cloud."""
    recommended = recommend_preset(hw)
    raw_options = [
        (
            "lite",
            f"lite  ({PRESET_DOWNLOAD_SIZES['lite']}) — 8 GB RAM / CPU: "
            "Qwen2.5-Coder-1.5B + gemma4:e2b (mode = single)",
        ),
        (
            "qwen",
            f"qwen  ({PRESET_DOWNLOAD_SIZES['qwen']}) — 12–24+ GB RAM: "
            "Qwen2.5-Coder-7B + DeepSeek-R1-Distill-7B + 1.5B (mode = auto)",
        ),
        (
            "cloud",
            "cloud — Hosted cloud providers (available in v1.3)",
        ),
    ]
    labeled_options = [
        (key, f"{desc} (Recommended)" if key == recommended else desc) for key, desc in raw_options
    ]
    default_idx = 0 if recommended == "lite" else 1

    table = Table(
        title="Recommended Setup Options",
        title_style="bold cyan",
        border_style="bright_blue",
        show_header=True,
        header_style="bold white",
    )
    table.add_column("#", style="bold", width=4)
    table.add_column("Option", style="bold green", width=10)
    table.add_column("Download Size", width=14)
    table.add_column("Details", width=56)

    for idx, (key, desc) in enumerate(labeled_options, 1):
        table.add_row(str(idx), key, PRESET_DOWNLOAD_SIZES[key], desc.split(" — ", 1)[-1])

    console.print()
    console.print(table)
    console.print()

    interactive = is_interactive() if interactive_override is None else interactive_override
    if not interactive and choice_fn is None:
        raise PreflightSetupError(
            f"Non-interactive terminal detected. Run `lathe models preset {recommended} --global` "
            "to configure automatically."
        )

    while True:
        if choice_fn is not None:
            picked = choice_fn(labeled_options, default_idx).strip().lower()
        else:
            picked = _select_with_arrow_or_number(
                labeled_options, default_index=default_idx, console=console
            ).strip().lower()

        if picked in ("1", "lite"):
            return get_preset("lite")
        if picked in ("2", "qwen"):
            return get_preset("qwen")
        if picked in ("3", "cloud"):
            console.print(
                "[yellow]Cloud preset is available in v1.3. "
                "Please choose 'lite' or 'qwen' for local setup now.[/yellow]\n"
            )
            if choice_fn is not None and picked == "cloud":
                # Avoid infinite loop in scripted mocks that only return once
                raise PreflightSetupError("Cloud preset is available in v1.3.")
            continue
        console.print("[yellow]Please choose option 1 (lite) or 2 (qwen).[/yellow]")


def _ensure_ollama_step(
    console: Console,
    platform_name: str | None = None,
    confirm_fn: Callable[[str], bool] | None = None,
    interactive_override: bool | None = None,
    probe_fn: Callable[..., tuple[bool, str, list[str], list[dict[str, Any]], str]] = probe_ollama_tags_sync,
    is_installed_fn: Callable[[str | None], bool] = is_ollama_installed,
    start_fn: Callable[..., tuple[bool, str]] = start_ollama_daemon,
    run_install_fn: Callable[..., Any] = subprocess.run,
) -> tuple[str, list[dict[str, Any]]]:
    """Ensure Ollama is installed and running, reusing Phase 3 auto-start."""
    interactive = is_interactive() if interactive_override is None else interactive_override

    ok, active_url, _tried, raw_models, _err = probe_fn(timeout=2.0)
    if ok:
        console.print(f"[green]✓ Ollama is running at {active_url}[/green]")
        return active_url, raw_models

    if not is_installed_fn(platform_name):
        install_cmd_str, install_target = get_ollama_install_command(platform_name)
        console.print(f"[yellow]Ollama does not appear to be installed.[/yellow]")
        console.print(f"Install command for your OS: [bold cyan]{install_cmd_str}[/bold cyan]")

        if not interactive and confirm_fn is None:
            raise PreflightSetupError(
                f"Ollama is not installed. Run `{install_cmd_str}` and re-run `lathe setup`."
            )

        should_install = (
            confirm_fn(f"Run `{install_cmd_str}` now?")
            if confirm_fn is not None
            else __import__("typer").confirm("Install Ollama now?", default=True)
        )
        if not should_install:
            raise PreflightSetupError(
                f"Please install Ollama (`{install_cmd_str}`) and re-run `lathe setup`."
            )

        console.print(f"[cyan]Running: {install_cmd_str}...[/cyan]")
        try:
            use_shell = isinstance(install_target, str)
            res = run_install_fn(install_target, shell=use_shell, check=False)
            if getattr(res, "returncode", 1) != 0:
                raise PreflightSetupError(
                    f"Ollama installer exited with code {res.returncode}. "
                    f"Install manually via `{install_cmd_str}` or https://ollama.com/download."
                )
        except PreflightSetupError:
            raise
        except Exception as exc:
            raise PreflightSetupError(
                f"Failed to install Ollama automatically ({exc}). "
                f"Run `{install_cmd_str}` manually."
            ) from exc

    # Reuse Phase 3 start prompt & 20s polling
    if not interactive and confirm_fn is None:
        raise PreflightSetupError(
            f"Ollama isn't running at {resolve_ollama_base_url()}. Start Ollama and re-run `lathe setup`."
        )

    should_start = (
        confirm_fn("Ollama isn't running. Start it now?")
        if confirm_fn is not None
        else __import__("typer").confirm("Ollama isn't running. Start it now?", default=True)
    )
    if not should_start:
        raise PreflightSetupError("Ollama is required for local setup. Start Ollama and re-run `lathe setup`.")

    console.print("[cyan]Starting Ollama and waiting for /api/tags...[/cyan]")
    started, active_url = start_fn(wait_seconds=20.0, platform_name=platform_name)
    if not started:
        raise PreflightSetupError(
            "Could not connect to Ollama after 20s. Please start Ollama manually and run `lathe setup` again."
        )
    ok, active_url, _tried, raw_models, _err = probe_fn(base_url=active_url, timeout=2.0)
    if not ok:
        raise PreflightSetupError(f"Ollama is still not responding at {active_url}.")

    console.print(f"[green]✓ Ollama is online at {active_url}[/green]")
    return active_url, raw_models


async def _pull_and_probe_models(
    preset: ModelPreset,
    base_url: str,
    raw_models: list[dict[str, Any]],
    console: Console,
    pull_fn: Any | None = None,
    probe_model_fn: Any | None = None,
) -> None:
    """Download missing preset models with progress bars and probe tool capabilities."""
    installed_names = [str(m.get("name", "")) for m in raw_models if m.get("name")]
    pull_impl = pull_fn or pull_model_with_progress
    probe_impl = probe_model_fn or probe_model

    for model in preset.get_unique_models():
        if any(_models_match(model, inst) for inst in installed_names):
            console.print(f"  [green]✓[/green] {model} already downloaded.")
        else:
            console.print(f"  [cyan]↓[/cyan] Downloading {model}...")
            res = pull_impl(model=model, base_url=base_url, console=console)
            if asyncio.iscoroutine(res):
                await res

        console.print(f"  [cyan]🔍[/cyan] Probing {model}...")
        try:
            proto = probe_impl(model=model, base_url=base_url, console=console)
            if asyncio.iscoroutine(proto):
                proto = await proto
            console.print(f"  [green]✓[/green] {model} tool protocol: [bold cyan]{proto}[/bold cyan]")
        except Exception as exc:
            console.print(f"  [dim]Probe notice ({exc}); fallback mode will be used.[/dim]")


async def _run_router_smoke_test(
    preset: ModelPreset,
    base_url: str,
    smoke_fn: Any | None = None,
) -> tuple[str, float]:
    """Ask router model a short hello test prompt and return (answer, elapsed_seconds)."""
    t0 = time.perf_counter()
    if smoke_fn is not None:
        answer = smoke_fn(preset.router, base_url)
        if asyncio.iscoroutine(answer):
            answer = await answer
        return str(answer).strip(), time.perf_counter() - t0

    client = OllamaClient(role_config=preset.router, base_url=base_url, timeout=90.0)
    client._preflight_done = True
    msg = await client.complete([Message(role="user", content="Say hello in one short sentence")])
    return (msg.content or "").strip(), time.perf_counter() - t0


def run_setup_wizard(
    console: Console | None = None,
    platform_name: str | None = None,
    confirm_fn: Callable[[str], bool] | None = None,
    choice_fn: Callable[[list[tuple[str, str]], int], str] | None = None,
    interactive_override: bool | None = None,
    probe_fn: Any | None = None,
    is_installed_fn: Callable[[str | None], bool] | None = None,
    start_fn: Any | None = None,
    run_install_fn: Any | None = None,
    hardware_fn: Callable[[], HardwareInfo] | None = None,
    pull_fn: Any | None = None,
    probe_model_fn: Any | None = None,
    smoke_fn: Any | None = None,
    global_config_path: Path | None = None,
) -> Path:
    """Run the complete 7-step interactive Lathe setup wizard and return the written config path."""
    out_console = console or Console()

    # 1. Welcome screen
    out_console.print(
        Panel(
            "[bold white]Welcome to Lathe First-Time Setup[/bold white]\n\n"
            "This wizard will get Lathe ready to run locally in 4 quick steps:\n"
            "  [bold cyan]1.[/bold cyan] Verify Ollama is installed and running\n"
            "  [bold cyan]2.[/bold cyan] Detect your RAM and GPU hardware\n"
            "  [bold cyan]3.[/bold cyan] Download & configure the best models in your global config\n"
            "  [bold cyan]4.[/bold cyan] Send a quick test prompt to verify everything responds",
            title="[bold cyan]Lathe Setup Wizard[/bold cyan]",
            border_style="bright_cyan",
        )
    )

    # 2. Check / install / start Ollama
    active_url, raw_models = _ensure_ollama_step(
        console=out_console,
        platform_name=platform_name,
        confirm_fn=confirm_fn,
        interactive_override=interactive_override,
        probe_fn=probe_fn or probe_ollama_tags_sync,
        is_installed_fn=is_installed_fn or is_ollama_installed,
        start_fn=start_fn or start_ollama_daemon,
        run_install_fn=run_install_fn or subprocess.run,
    )

    # 3. Detect hardware
    hw = hardware_fn() if hardware_fn is not None else detect_hardware(platform_name=platform_name)
    hw_table = Table(
        title="Detected Hardware",
        title_style="bold cyan",
        border_style="bright_blue",
        show_header=True,
        header_style="bold white",
    )
    hw_table.add_column("Property", style="bold", width=18)
    hw_table.add_column("Detected Value", width=44)
    ram_str = (
        f"{hw.total_ram_gb:.1f} GB ({format_bytes(hw.total_ram_bytes)})"
        if hw.total_ram_gb is not None and hw.total_ram_bytes is not None
        else "Unknown"
    )
    hw_table.add_row("Operating System", f"{hw.os_name} ({hw.arch})")
    hw_table.add_row("Total RAM", ram_str)
    hw_table.add_row("GPU", hw.gpu_label)
    out_console.print()
    out_console.print(hw_table)

    # 4. Recommend & choose preset
    chosen_preset = choose_setup_preset(
        hw=hw,
        console=out_console,
        choice_fn=choice_fn,
        interactive_override=interactive_override,
    )

    # 5. Pull models, probe capabilities, write GLOBAL config
    out_console.print(
        f"\n[bold cyan]Step 3: Downloading & probing '{chosen_preset.name}' models...[/bold cyan]"
    )
    asyncio.run(
        _pull_and_probe_models(
            preset=chosen_preset,
            base_url=active_url,
            raw_models=raw_models,
            console=out_console,
            pull_fn=pull_fn,
            probe_model_fn=probe_model_fn,
        )
    )

    target_global = global_config_path or get_global_config_path()
    apply_preset_to_toml_file(chosen_preset, target_global)
    out_console.print(f"[green]✓ Saved global configuration to {target_global}[/green]")

    # 6. Test prompt to router model
    out_console.print("\n[bold cyan]Step 4: Testing router model...[/bold cyan]")
    smoke_answer = "(skipped)"
    smoke_elapsed = 0.0
    try:
        smoke_answer, smoke_elapsed = asyncio.run(
            _run_router_smoke_test(chosen_preset, active_url, smoke_fn=smoke_fn)
        )
        out_console.print(
            f"[green]✓ Router response ({smoke_elapsed:.2f}s):[/green] {smoke_answer}"
        )
    except Exception as exc:
        out_console.print(f"[yellow]Notice: Test prompt failed ({exc})[/yellow]")

    # 7. Summary and next step
    out_console.print()
    out_console.print(
        Panel(
            f"[bold green]Lathe Setup Complete![/bold green]\n\n"
            f"  [bold]Preset:[/bold]        {chosen_preset.name} (mode = {chosen_preset.mode})\n"
            f"  [bold]Global Config:[/bold] {target_global}\n"
            f"  [bold]Coder Model:[/bold]   {chosen_preset.coder.model}\n"
            f"  [bold]Router Model:[/bold]  {chosen_preset.router.model} ({smoke_elapsed:.2f}s)\n"
            f"  [bold]Planner Model:[/bold] {chosen_preset.planner.model}\n\n"
            f"[bold cyan]Next:[/bold cyan] cd into a project folder and run `lathe`",
            title="[bold green]Ready to Code Locally[/bold green]",
            border_style="green",
        )
    )

    return target_global
