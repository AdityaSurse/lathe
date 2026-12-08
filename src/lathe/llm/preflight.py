"""Self-healing preflight helpers for Ollama connectivity, missing models, and HF tokens."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
from rich.console import Console

from lathe.llm.base import LLMError, ModelNotFoundError

DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"

# Map common sharded/stem model names to verified single-file bartowski GGUF equivalents
SHARDED_TO_BARTOWSKI: dict[str, str] = {
    "qwen2.5-coder-7b-instruct": "hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M",
    "qwen2.5-coder-14b-instruct": "hf.co/bartowski/Qwen2.5-Coder-14B-Instruct-GGUF:Q4_K_M",
    "qwen2.5-coder-32b-instruct": "hf.co/bartowski/Qwen2.5-Coder-32B-Instruct-GGUF:Q4_K_M",
    "deepseek-r1-distill-qwen-7b": "hf.co/bartowski/DeepSeek-R1-Distill-Qwen-7B-GGUF:Q4_K_M",
    "deepseek-r1-distill-qwen-14b": "hf.co/bartowski/DeepSeek-R1-Distill-Qwen-14B-GGUF:Q4_K_M",
    "deepseek-r1-distill-llama-8b": "hf.co/bartowski/DeepSeek-R1-Distill-Llama-8B-GGUF:Q4_K_M",
}


class PreflightSetupError(LLMError):
    """Raised when automated preflight setup fails or is aborted in non-TTY mode."""


def silence_hf_warnings() -> None:
    """Silence noisy huggingface_hub symlink, progress bar, and unauthenticated warnings."""
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("HF_HUB_VERBOSITY", "error")
    logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
    warnings.filterwarnings("ignore", message=r".*unauthenticated requests.*", category=UserWarning)
    warnings.filterwarnings("ignore", module=r"huggingface_hub.*")


def is_interactive() -> bool:
    """Return True when running in an interactive terminal session."""
    return bool(sys.stdin.isatty())


def resolve_ollama_base_url(configured_url: str | None = None) -> str:
    """Resolve Ollama base URL, honoring OLLAMA_HOST and defaulting to http://127.0.0.1:11434."""
    raw = (configured_url or os.environ.get("OLLAMA_HOST") or DEFAULT_OLLAMA_BASE_URL).strip()
    if not raw:
        raw = DEFAULT_OLLAMA_BASE_URL
    if "://" not in raw:
        raw = f"http://{raw}"
    return raw.rstrip("/")


def get_localhost_fallback_url(base_url: str) -> str | None:
    """If base_url targets localhost, return the equivalent 127.0.0.1 URL; else None."""
    parsed = urlsplit(base_url)
    if parsed.hostname and parsed.hostname.lower() == "localhost":
        netloc = parsed.netloc.replace(parsed.hostname, "127.0.0.1", 1)
        return urlunsplit(
            (parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment)
        ).rstrip("/")
    return None


def get_manual_ollama_instructions(platform_name: str | None = None) -> str:
    """Return exact manual start instructions for the active OS."""
    plat = (platform_name or sys.platform).lower()
    if plat == "darwin":
        return (
            "Open the Ollama app (`open -a Ollama` or from Applications), "
            "wait a few seconds, then check `ollama list`."
        )
    if plat.startswith("win"):
        return (
            "Open Ollama from the Windows Start menu (confirm the llama icon is in the tray) "
            "or run `ollama serve` in another PowerShell window, then check `ollama list`."
        )
    return (
        "Start Ollama (`systemctl --user start ollama`, `sudo systemctl start ollama`, "
        "or `ollama serve`), then check `ollama list`."
    )


def estimate_model_size_label(model: str) -> str:
    """Return a friendly approximate download size label for common model names."""
    low = model.lower()
    if "nomic-embed-text" in low:
        return "~275 MB"
    if "1.5b" in low or "e2b" in low:
        return "~1.0–1.6 GB"
    if "3b" in low or "4b" in low or "e4b" in low:
        return "~2.5–3.2 GB"
    if "7b" in low or "8b" in low:
        return "~4.7 GB"
    if "14b" in low:
        return "~9.0 GB"
    if "32b" in low:
        return "~19 GB"
    return "unknown size"


def is_sharded_gguf_error(error_text: str) -> bool:
    """Return True if an Ollama pull error indicates a sharded GGUF repository."""
    low = error_text.lower()
    return "sharded" in low or ("split" in low and "gguf" in low)


def suggest_unsharded_model(model: str) -> str | None:
    """Return single-file bartowski GGUF equivalent if model matches a known sharded mapping."""
    cleaned = model.strip()
    if cleaned.startswith("hf.co/"):
        cleaned = cleaned[6:]
    quant = "Q4_K_M"
    if ":" in cleaned:
        cleaned, quant_part = cleaned.rsplit(":", 1)
        if quant_part:
            quant = quant_part
    repo_name = cleaned.split("/")[-1].lower()
    if repo_name.endswith("-gguf"):
        repo_name = repo_name[:-5]
    for stem, bartowski_default in SHARDED_TO_BARTOWSKI.items():
        if repo_name == stem or stem in repo_name:
            base_repo = bartowski_default.rsplit(":", 1)[0]
            return f"{base_repo}:{quant}"
    return None


def probe_ollama_tags_sync(
    base_url: str | None = None,
    timeout: float = 2.0,
    client: httpx.Client | None = None,
) -> tuple[bool, str, list[str], list[dict[str, Any]], str]:
    """Check /api/tags synchronously, retrying localhost once with 127.0.0.1."""
    primary = resolve_ollama_base_url(base_url)
    urls_to_try = [primary]
    fallback = get_localhost_fallback_url(primary)
    if fallback and fallback not in urls_to_try:
        urls_to_try.append(fallback)

    tried: list[str] = []
    last_err = ""
    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout)

    try:
        for url in urls_to_try:
            tried.append(url)
            try:
                resp = http_client.get(f"{url}/api/tags", timeout=timeout)
                if resp.status_code == 200:
                    data = resp.json()
                    raw_models = data.get("models", [])
                    models = [m for m in raw_models if isinstance(m, dict)]
                    return (True, url, tried, models, "")
                last_err = f"HTTP {resp.status_code}"
            except (httpx.ConnectError, httpx.TimeoutException, OSError) as exc:
                last_err = str(exc)
            except Exception as exc:
                last_err = str(exc)
    finally:
        if owns_client:
            http_client.close()

    return (False, primary, tried, [], last_err)


def start_ollama_daemon(
    base_url: str | None = None,
    wait_seconds: float = 20.0,
    poll_interval: float = 0.5,
    platform_name: str | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    probe_fn: Callable[..., tuple[bool, str, list[str], list[dict[str, Any]], str]] | None = None,
) -> tuple[bool, str]:
    """Launch Ollama for the current OS and poll /api/tags for up to wait_seconds."""
    plat = (platform_name or sys.platform).lower()
    check_fn = probe_fn or probe_ollama_tags_sync

    try:
        if plat == "darwin":
            subprocess.Popen(
                ["open", "-a", "Ollama"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        elif plat.startswith("win"):
            local_app_data = os.environ.get("LOCALAPPDATA", "")
            exe_path = (
                Path(local_app_data) / "Programs" / "Ollama" / "ollama app.exe"
                if local_app_data
                else None
            )
            creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
            if exe_path is not None and exe_path.is_file():
                subprocess.Popen(
                    [str(exe_path)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creationflags,
                )
            else:
                subprocess.Popen(
                    ["ollama", "serve"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creationflags,
                )
        else:
            started_systemd = False
            try:
                res = subprocess.run(
                    ["systemctl", "--user", "start", "ollama"],
                    capture_output=True,
                    check=False,
                    timeout=5.0,
                )
                started_systemd = res.returncode == 0
            except Exception:
                started_systemd = False

            if not started_systemd:
                subprocess.Popen(
                    ["ollama", "serve"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
    except Exception:
        return (False, resolve_ollama_base_url(base_url))

    deadline = time.monotonic() + wait_seconds
    while True:
        ok, active_url, _, _, _ = check_fn(base_url=base_url, timeout=1.5)
        if ok:
            return (True, active_url)
        if time.monotonic() >= deadline:
            break
        sleep_fn(poll_interval)

    return (False, resolve_ollama_base_url(base_url))


def _prompt_confirm(
    question: str,
    default: bool = True,
    confirm_fn: Callable[[str], bool] | None = None,
) -> bool:
    """Ask a Y/n confirmation question using custom callback or typer.confirm."""
    if confirm_fn is not None:
        return confirm_fn(question)
    import typer

    return bool(typer.confirm(question, default=default))


def _ensure_ollama_running(
    base_url: str | None,
    out_console: Console,
    interactive: bool,
    confirm_fn: Callable[[str], bool] | None,
    check_fn: Callable[..., tuple[bool, str, list[str], list[dict[str, Any]], str]],
    launcher_fn: Callable[..., tuple[bool, str]],
) -> tuple[str, list[dict[str, Any]]]:
    """Ensure Ollama daemon is reachable, offering to start it interactively if needed."""
    ok, active_url, _tried, raw_models, _err = check_fn(base_url=base_url, timeout=2.0)
    if ok:
        return active_url, raw_models

    manual = get_manual_ollama_instructions()
    if not interactive and confirm_fn is None:
        msg = f"Ollama isn't running at {active_url}. {manual}"
        out_console.print(f"[red]{msg}[/red]")
        raise PreflightSetupError(msg)

    if _prompt_confirm("Ollama isn't running. Start it now?", default=True, confirm_fn=confirm_fn):
        out_console.print("[cyan]Starting Ollama...[/cyan]")
        started, active_url = launcher_fn(base_url=base_url, wait_seconds=20.0)
        if not started:
            msg = f"Could not start Ollama automatically. {manual}"
            out_console.print(f"[red]{msg}[/red]")
            raise PreflightSetupError(msg)
        ok, active_url, _tried, raw_models, _err = check_fn(base_url=active_url, timeout=2.0)
        if not ok:
            msg = f"Ollama is still not responding at {active_url}. {manual}"
            out_console.print(f"[red]{msg}[/red]")
            raise PreflightSetupError(msg)
        return active_url, raw_models

    msg = f"Ollama isn't running. {manual}"
    out_console.print(f"[yellow]{msg}[/yellow]")
    raise PreflightSetupError(msg)


def _needs_model_download(
    model: str,
    raw_models: list[dict[str, Any]],
    out_console: Console,
    interactive: bool,
    confirm_fn: Callable[[str], bool] | None,
) -> bool:
    """Return True if model must be pulled (after user confirmation), False if already installed."""
    from lathe.models.local import _models_match

    installed_names = [str(m.get("name", "")) for m in raw_models if m.get("name")]
    if any(_models_match(model, inst) for inst in installed_names):
        return False

    size_hint = estimate_model_size_label(model)
    pull_cmd = f"ollama pull {model}"

    if not interactive and confirm_fn is None:
        msg = f"{model} isn't downloaded ({size_hint}). Run `{pull_cmd}` and try again."
        out_console.print(f"[red]{msg}[/red]")
        raise ModelNotFoundError(model_name=model, suggestion=pull_cmd)

    if not _prompt_confirm(
        f"{model} isn't downloaded ({size_hint}). Download now?",
        default=True,
        confirm_fn=confirm_fn,
    ):
        out_console.print(f"[yellow]To download manually, run:[/yellow] [bold]{pull_cmd}[/bold]")
        raise ModelNotFoundError(model_name=model, suggestion=pull_cmd)

    return True


def _raise_pull_error(model: str, exc: Exception, out_console: Console) -> None:
    """Translate pull failures, catching sharded GGUF errors with bartowski suggestion."""
    err_msg = str(exc)
    if is_sharded_gguf_error(err_msg):
        alt = suggest_unsharded_model(model)
        if alt:
            hint = (
                f"{model} failed with a sharded GGUF error. "
                f"Use the single-file bartowski build instead: ollama pull {alt}"
            )
            out_console.print(f"[red]{hint}[/red]")
            raise ModelNotFoundError(model_name=model, suggestion=f"ollama pull {alt}") from exc
    raise PreflightSetupError(f"Failed to download '{model}': {exc}") from exc


def ensure_ollama_and_model_ready(
    model: str,
    base_url: str | None = None,
    console: Console | None = None,
    confirm_fn: Callable[[str], bool] | None = None,
    interactive_override: bool | None = None,
    probe_fn: Callable[..., tuple[bool, str, list[str], list[dict[str, Any]], str]] | None = None,
    start_fn: Callable[..., tuple[bool, str]] | None = None,
    pull_fn: Callable[[str, str], None] | None = None,
) -> str:
    """Verify Ollama is reachable and model is pulled, offering interactive fixes if needed."""
    out_console = console or Console()
    interactive = is_interactive() if interactive_override is None else interactive_override
    check_fn = probe_fn or probe_ollama_tags_sync
    launcher_fn = start_fn or start_ollama_daemon

    active_url, raw_models = _ensure_ollama_running(
        base_url, out_console, interactive, confirm_fn, check_fn, launcher_fn
    )
    if not _needs_model_download(model, raw_models, out_console, interactive, confirm_fn):
        return active_url

    try:
        if pull_fn is not None:
            pull_fn(model, active_url)
        else:
            import asyncio

            from lathe.models.pull import pull_model_with_progress

            asyncio.run(
                pull_model_with_progress(model=model, base_url=active_url, console=out_console)
            )
    except Exception as exc:
        _raise_pull_error(model, exc, out_console)

    return active_url


async def ensure_ollama_and_model_ready_async(
    model: str,
    base_url: str | None = None,
    console: Console | None = None,
    confirm_fn: Callable[[str], bool] | None = None,
    interactive_override: bool | None = None,
    probe_fn: Callable[..., tuple[bool, str, list[str], list[dict[str, Any]], str]] | None = None,
    start_fn: Callable[..., tuple[bool, str]] | None = None,
    pull_fn: Any | None = None,
) -> str:
    """Async version of ensure_ollama_and_model_ready safe to await inside running event loops."""
    import asyncio

    out_console = console or Console()
    interactive = is_interactive() if interactive_override is None else interactive_override
    check_fn = probe_fn or probe_ollama_tags_sync
    launcher_fn = start_fn or start_ollama_daemon

    active_url, raw_models = await asyncio.to_thread(
        _ensure_ollama_running,
        base_url,
        out_console,
        interactive,
        confirm_fn,
        check_fn,
        launcher_fn,
    )
    if not _needs_model_download(model, raw_models, out_console, interactive, confirm_fn):
        return active_url

    try:
        if pull_fn is not None:
            res = pull_fn(model, active_url)
            if asyncio.iscoroutine(res):
                await res
        else:
            from lathe.models.pull import pull_model_with_progress

            await pull_model_with_progress(model=model, base_url=active_url, console=out_console)
    except Exception as exc:
        _raise_pull_error(model, exc, out_console)

    return active_url


def check_hf_token_or_recover(
    config: Any,
    role_names: list[str] | None = None,
    console: Console | None = None,
    target_config_path: Path | None = None,
    interactive_override: bool | None = None,
    choice_fn: Callable[[str], str] | None = None,
) -> bool:
    """Check if any active role uses backend='hf' without HF_TOKEN and offer recovery.

    Returns True when execution may proceed (all active roles valid or switched to lite).
    Raises PreflightSetupError if user chooses setup/cancel or runs non-interactively.
    """
    from lathe.config import (
        get_global_config_path,
        get_hf_token,
        get_project_config_path,
        set_config_value,
    )
    from lathe.models.presets import PRESET_LITE

    if getattr(getattr(config, "settings", None), "privacy", "local-only") == "local-only":
        return True

    if get_hf_token():
        return True

    check_roles = role_names or ["planner", "coder", "router"]
    missing_roles: list[str] = []
    for r_name in check_roles:
        r_cfg = getattr(config.roles, r_name, None)
        if r_cfg is not None and r_cfg.backend == "hf":
            missing_roles.append(r_name)

    if config.roles.reviewer is not None and config.roles.reviewer.backend == "hf":
        if "reviewer" not in missing_roles:
            missing_roles.append("reviewer")

    if not missing_roles:
        return True

    out_console = console or Console()
    roles_label = ", ".join(missing_roles)
    out_console.print(
        f"[yellow]Role(s) {roles_label} use backend='hf' (Hugging Face cloud), "
        "which requires HF_TOKEN to be set.[/yellow]"
    )

    interactive = is_interactive() if interactive_override is None else interactive_override
    if not interactive and choice_fn is None:
        msg = (
            f"Missing HF_TOKEN for {roles_label}. Switch to the lite local model "
            "(or run `lathe setup` / set HF_TOKEN)."
        )
        out_console.print(f"[red]{msg}[/red]")
        raise PreflightSetupError(msg)

    prompt = "Choose an action: [1] Switch to lite local model (Ollama), [2] Run `lathe setup`, [3] Cancel"
    if choice_fn is not None:
        raw_choice = choice_fn(prompt).strip().lower()
    else:
        import typer

        raw_choice = typer.prompt(prompt, default="1").strip().lower()

    if raw_choice in ("1", "switch", "s", "lite", "y", "yes"):
        lite_roles = {
            "planner": PRESET_LITE.planner,
            "coder": PRESET_LITE.coder,
            "router": PRESET_LITE.router,
            "reviewer": PRESET_LITE.reviewer,
        }
        proj_path = get_project_config_path()
        cfg_path = target_config_path or (
            proj_path if proj_path.is_file() else get_global_config_path()
        )
        for r_name in missing_roles:
            lite_role = lite_roles[r_name]
            target_role = (
                config.roles.reviewer if r_name == "reviewer" else getattr(config.roles, r_name)
            )
            if target_role is not None:
                target_role.backend = "ollama"
                target_role.model = lite_role.model
                target_role.context_window = lite_role.context_window
            set_config_value(f"roles.{r_name}.backend", "ollama", cfg_path)
            set_config_value(f"roles.{r_name}.model", lite_role.model, cfg_path)
            set_config_value(
                f"roles.{r_name}.context_window", str(lite_role.context_window), cfg_path
            )
        out_console.print(
            f"[green]✓ Switched {roles_label} to lite local Ollama model(s) in '{cfg_path}'.[/green]"
        )
        return True

    if raw_choice in ("2", "setup"):
        msg = "Run `lathe setup` (or `lathe models preset lite --global`) to finish setup."
        out_console.print(f"[cyan]{msg}[/cyan]")
        raise PreflightSetupError(msg)

    msg = "Cancelled: HF_TOKEN is required for backend='hf'."
    out_console.print(f"[yellow]{msg}[/yellow]")
    raise PreflightSetupError(msg)
