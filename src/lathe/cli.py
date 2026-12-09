"""Command-line interface entry point for Lathe."""

import logging
import os
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table
from rich.tree import Tree
from typer._click.core import Context as ClickContext
from typer.core import TyperGroup

from lathe import __version__
from lathe.config import (
    COMMENTED_TOML_TEMPLATE,
    ConfigError,
    get_global_config_path,
    get_hf_token,
    get_project_config_path,
    load_config,
    set_config_value,
)
from lathe.models.cli import models_app

# Load local environment variables (.env) if present
load_dotenv()

# Silence noisy huggingface_hub symlink, progress, and unauthenticated warnings in process
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
warnings.filterwarnings("ignore", message=r".*unauthenticated requests.*", category=UserWarning)
warnings.filterwarnings("ignore", module=r"huggingface_hub.*")


class DefaultTaskGroup(TyperGroup):
    """Custom TyperGroup routing non-subcommand arguments to one-shot task execution."""

    def parse_args(self, ctx: ClickContext, args: list[str]) -> list[str]:
        """Route unrecognized positional arguments to the hidden __task__ command."""
        args_list = list(args)
        pos_idx = -1
        i = 0
        while i < len(args_list):
            a = args_list[i]
            if a in (
                "--auto",
                "--yolo",
                "--dual",
                "-v",
                "--version",
                "--profile-startup",
                "--help",
                "-h",
            ) or a.startswith("-"):
                i += 1
            else:
                pos_idx = i
                break

        if pos_idx != -1:
            cmd_name = args_list[pos_idx]
            if self.get_command(ctx, cmd_name) is None:
                args_list.insert(pos_idx, "__task__")
        return super().parse_args(ctx, args_list)


class MergeGroup(TyperGroup):
    """Custom TyperGroup routing non-subcommand positional arguments as the merge name."""

    def parse_args(self, ctx: ClickContext, args: list[str]) -> list[str]:
        """Route unrecognized positional arguments to --name option for the merge wizard."""
        args_list = list(args)
        pos_idx = -1
        i = 0
        while i < len(args_list):
            a = args_list[i]
            if a in ("--name", "-n"):
                i += 2
            elif a.startswith("-"):
                i += 1
            else:
                pos_idx = i
                break

        if pos_idx != -1:
            cmd_name = args_list[pos_idx]
            if self.get_command(ctx, cmd_name) is None:
                name_arg = args_list.pop(pos_idx)
                args_list.extend(["--name", name_arg])
        return super().parse_args(ctx, args_list)


app = typer.Typer(
    cls=DefaultTaskGroup,
    name="lathe",
    help="Lathe: Terminal AI coding agent using local and open-source LLMs.",
)
config_app = typer.Typer(
    name="config",
    help="Inspect and manage Lathe configuration files.",
    no_args_is_help=True,
)
merge_app = typer.Typer(
    cls=MergeGroup,
    name="merge",
    help="Model merging with mergekit.",
    no_args_is_help=False,
)
keys_app = typer.Typer(
    name="keys",
    help="Manage cloud provider API keys in the OS keychain.",
    no_args_is_help=True,
)
app.add_typer(config_app, name="config")
app.add_typer(models_app, name="models")
app.add_typer(merge_app, name="merge")
app.add_typer(keys_app, name="keys")

console = Console()


def version_callback(value: bool) -> None:
    """Print the package version and exit."""
    if value:
        console.print(f"lathe version {__version__}")
        raise typer.Exit()


def profile_startup_imports(limit: int = 15) -> tuple[list[tuple[str, float, float]], float]:
    """Run Python with -X importtime to collect the slowest startup imports.

    Returns:
        (top_imports, total_ms): top imports as (module_name, self_ms, cumulative_ms)
        sorted descending by self_ms, plus cumulative CLI import time in ms.
    """
    import re

    proc = subprocess.run(
        [sys.executable, "-X", "importtime", "-c", "import lathe.cli"],
        capture_output=True,
        text=True,
        check=False,
    )
    output = (proc.stderr or "") + "\n" + (proc.stdout or "")
    pattern = re.compile(r"^\s*import time:\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(.+?)\s*$")
    entries: list[tuple[str, float, float]] = []
    total_ms = 0.0

    for line in output.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        self_ms = int(match.group(1)) / 1000.0
        cum_ms = int(match.group(2)) / 1000.0
        module_name = match.group(3).strip()
        if module_name == "lathe.cli":
            total_ms = cum_ms
        entries.append((module_name, self_ms, cum_ms))

    entries.sort(key=lambda item: item[1], reverse=True)
    return entries[:limit], total_ms


def profile_startup_callback(value: bool) -> None:
    """Print the 15 slowest startup imports and exit."""
    if not value:
        return

    entries, total_ms = profile_startup_imports(limit=15)
    table = Table(title="Top 15 Slowest Startup Imports")
    table.add_column("#", style="dim", justify="right")
    table.add_column("Module", style="bold cyan")
    table.add_column("Self (ms)", justify="right", style="green")
    table.add_column("Cumulative (ms)", justify="right")

    for idx, (mod_name, self_ms, cum_ms) in enumerate(entries, start=1):
        table.add_row(str(idx), mod_name, f"{self_ms:.2f}", f"{cum_ms:.2f}")

    console.print(table)
    console.print(f"[dim]Total lathe.cli import time: {total_ms:.2f} ms[/dim]")
    raise typer.Exit()


@app.command(name="__task__", hidden=True)
def run_task(
    ctx: typer.Context,
    task_words: list[str] = typer.Argument(..., help="Task prompt for one-shot agent execution."),
) -> None:
    """Execute a task in one-shot mode and exit."""
    from lathe.config import load_config
    from lathe.orchestrator.agent import run_one_shot
    from lathe.orchestrator.dual import run_dual_one_shot
    from lathe.orchestrator.router import run_routed_one_shot

    auto = ctx.obj.get("auto", False) if ctx.obj else False
    yolo = ctx.obj.get("yolo", False) if ctx.obj else False
    dual = ctx.obj.get("dual", False) if ctx.obj else False
    task = " ".join(task_words)

    active_cfg = load_config(require_secrets=False)
    current_mode = "dual" if dual else getattr(active_cfg.settings, "mode", "auto")

    from lathe.llm.preflight import PreflightSetupError

    try:
        if current_mode == "dual":
            run_dual_one_shot(task, auto=auto, yolo=yolo)
        elif current_mode == "single":
            run_one_shot(task, auto=auto, yolo=yolo)
        else:  # "auto"
            run_routed_one_shot(task, auto=auto, yolo=yolo, config=active_cfg)
    except PreflightSetupError as err:
        console.print(f"[red]{err}[/red]")
        raise typer.Exit(code=1) from err
    raise typer.Exit(0)


@app.command(name="map")
def map_cmd(
    budget: int = typer.Option(
        2048,
        "--budget",
        "-b",
        help="Token budget limit for the repository map.",
    ),
) -> None:
    """Print the repository symbol map and definition hierarchy."""
    from lathe.safety.guard import check_is_project_folder

    is_proj, msg = check_is_project_folder(Path.cwd())
    if not is_proj:
        console.print(msg or "Not in a project folder — cd into a project for full features.")
        return

    from lathe.context.repomap import RepoMap

    rm = RepoMap(workspace_root=Path.cwd(), token_budget=budget)
    map_text = rm.get_repo_map()
    if map_text:
        console.print(map_text)
    else:
        console.print("[dim]No symbols found or empty repository.[/dim]")


@app.command(name="index")
def index_cmd(
    rebuild: bool = typer.Option(
        False,
        "--rebuild",
        "-r",
        help="Rebuild the entire semantic code index from scratch.",
    ),
    stats: bool = typer.Option(
        False,
        "--stats",
        "-s",
        help="Display semantic code index statistics without rebuilding.",
    ),
) -> None:
    """Build or incrementally refresh the semantic code vector index."""
    from lathe.safety.guard import check_is_project_folder

    is_proj, msg = check_is_project_folder(Path.cwd())
    if not is_proj:
        console.print(msg or "Not in a project folder — cd into a project for full features.")
        return
    from rich.progress import (
        BarColumn,
        Progress,
        SpinnerColumn,
        TaskProgressColumn,
        TextColumn,
        TimeElapsedColumn,
    )

    from lathe.context.index import CodeIndex

    index = CodeIndex(workspace_root=Path.cwd())

    if stats:
        st = index.get_stats()
        console.print("\n[bold cyan]Lathe Code Index Statistics[/bold cyan]")
        console.print(f"  Files Indexed:   [green]{st['files']}[/green]")
        console.print(f"  Chunks Indexed:  [green]{st['chunks']}[/green]")
        console.print(f"  Database Size:   [dim]{st['db_size_bytes'] / 1024:.1f} KB[/dim]")
        console.print(f"  Database Path:   [dim]{st['db_path']}[/dim]\n")
        return

    added, modified, deleted = index.get_stale_status()
    total_files = len(added) + len(modified)

    if not rebuild and total_files == 0 and len(deleted) == 0:
        st = index.get_stats()
        console.print(
            f"[green]✓[/green] Semantic index is up to date ({st['files']} files, "
            f"{st['chunks']} chunks)."
        )
        return

    action_label = "Rebuilding" if rebuild else "Refreshing"
    console.print(f"\n[bold blue]Lathe Code Index[/bold blue]: {action_label} vector index...\n")

    with Progress(
        SpinnerColumn(),
        TextColumn("[bold cyan]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task("Indexing files...", total=max(total_files, 1))

        def on_progress(rel_path: str, current: int, total: int) -> None:
            progress.update(
                task_id,
                total=total,
                completed=current,
                description=f"Indexing: [dim]{rel_path}[/dim]",
            )

        res = index.refresh(progress_callback=on_progress, force=rebuild)
        progress.update(task_id, completed=max(total_files, 1), description="Indexing complete")

    console.print(
        f"[green]✓[/green] Index {action_label.lower()} complete: "
        f"[bold]{res['files_indexed']}[/bold] files processed, "
        f"[bold]{res['chunks_indexed']}[/bold] chunks embedded, "
        f"[dim]{res['chunks_reused']} chunks reused[/dim], "
        f"[dim]{res['files_deleted']} files removed[/dim].\n"
    )


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: bool | None = typer.Option(
        None,
        "--version",
        "-v",
        help="Show version and exit.",
        callback=version_callback,
        is_eager=True,
    ),
    profile_startup: bool = typer.Option(
        False,
        "--profile-startup",
        help="Print the 15 slowest startup imports and exit.",
        callback=profile_startup_callback,
        is_eager=True,
    ),
    auto: bool = typer.Option(
        False,
        "--auto",
        help="Auto-approve write tools while still prompting for shell execution.",
    ),
    yolo: bool = typer.Option(
        False,
        "--yolo",
        help="Approve all operations automatically (dangerous; blocklist still enforced).",
    ),
    dual: bool = typer.Option(
        False,
        "--dual",
        help="Run in dual mode (planner creates plan, coder executes each step).",
    ),
    resume: bool = typer.Option(
        False,
        "--resume",
        "-r",
        help="Resume a previous session selected from a list.",
    ),
    continue_session: bool = typer.Option(
        False,
        "--continue",
        "-c",
        help="Continue the most recent session.",
    ),
    mcp: bool = typer.Option(
        False,
        "--mcp",
        help="Enable Model Context Protocol (MCP) servers configured in lathe.toml.",
    ),
) -> None:
    """Lathe terminal AI coding agent."""
    ctx.ensure_object(dict)
    ctx.obj["auto"] = auto
    ctx.obj["yolo"] = yolo
    ctx.obj["dual"] = dual
    ctx.obj["resume"] = resume
    ctx.obj["continue"] = continue_session
    ctx.obj["mcp"] = mcp

    if yolo:
        from lathe.safety.permissions import PermissionEngine, PermissionMode

        engine = PermissionEngine(Path.cwd(), mode=PermissionMode.YOLO, console=console)
        engine.emit_yolo_warning()

    if ctx.invoked_subcommand != "setup":
        _maybe_print_first_time_hint(console)

    if ctx.invoked_subcommand is None:
        from lathe.ui.repl import start_repl

        start_repl(
            auto=auto,
            yolo=yolo,
            resume=resume,
            continue_last=continue_session,
            enable_mcp=mcp,
        )


def _maybe_print_first_time_hint(out_console: Console) -> None:
    """Print one-time hint on the first command run when no global config exists."""
    try:
        g_path = get_global_config_path()
        marker = g_path.parent / ".setup_hint_shown"
        if not g_path.exists() and not marker.exists():
            out_console.print("[dim]First time? Run `lathe setup`.[/dim]")
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
    except OSError:
        pass


@app.command(name="setup")
def setup_cmd() -> None:
    """Run the friendly interactive first-time setup wizard."""
    from lathe.llm.preflight import PreflightSetupError
    from lathe.setup_wizard import run_setup_wizard

    try:
        run_setup_wizard(console=console)
    except PreflightSetupError as err:
        console.print(f"[red]{err}[/red]")
        raise typer.Exit(code=1) from err


@app.command()
def doctor() -> None:
    """Run diagnostics checking Python, Git, Ollama runtime, models, and HF token."""
    table = Table(
        title="Lathe System Diagnostics",
        title_style="bold cyan",
        border_style="bright_blue",
        show_header=True,
        header_style="bold white",
    )
    table.add_column("Component / Check", style="bold", width=22)
    table.add_column("Status", no_wrap=True)
    table.add_column("Details", style="dim")

    # 1. Python Version
    py_major = sys.version_info.major
    py_minor = sys.version_info.minor
    py_micro = sys.version_info.micro
    py_ver_str = f"{py_major}.{py_minor}.{py_micro}"
    if (py_major, py_minor) >= (3, 11):
        table.add_row("Python", "[green]Pass[/green]", f"v{py_ver_str} (>=3.11 required)")
    else:
        table.add_row(
            "Python",
            "[red]Fail[/red]",
            f"v{py_ver_str} (Python >=3.11 is required)",
        )

    # 2. Git Binary
    git_path = shutil.which("git")
    if git_path:
        try:
            git_ver_proc = subprocess.run(
                ["git", "--version"],
                capture_output=True,
                text=True,
                check=False,
            )
            git_ver = git_ver_proc.stdout.strip() or "Installed"
            table.add_row("Git", "[green]Pass[/green]", f"{git_ver} ({git_path})")
        except Exception as e:
            table.add_row("Git", "[green]Pass[/green]", f"Found at {git_path} ({e})")
    else:
        table.add_row("Git", "[red]Fail[/red]", "git executable not found on PATH")

    # 3 & 4. Ollama Runtime Service & Models
    from lathe.llm.preflight import probe_ollama_tags_sync

    ollama_running, ollama_url, tried_urls, raw_models, probe_err = probe_ollama_tags_sync(
        timeout=2.0
    )
    tried_str = " -> ".join(tried_urls)
    installed_models: list[str] = []

    if ollama_running:
        url_detail = f"Online at {ollama_url}"
        if len(tried_urls) > 1:
            url_detail += f" (tried {tried_str})"
        table.add_row("Ollama Service", "[green]Pass[/green]", url_detail)
        for m in raw_models:
            if isinstance(m, dict) and "name" in m:
                installed_models.append(str(m["name"]))
    else:
        reason = probe_err if probe_err.startswith("HTTP ") else "is Ollama running?"
        table.add_row(
            "Ollama Service",
            "[yellow]Warning[/yellow]",
            f"Not reachable at {tried_str} ({reason})",
        )

    # Ollama Models list
    if ollama_running:
        if installed_models:
            preview = ", ".join(installed_models[:4])
            if len(installed_models) > 4:
                preview += f" (+{len(installed_models) - 4} more)"
            table.add_row(
                "Ollama Models",
                "[green]Pass[/green]",
                f"{len(installed_models)} available: {preview}",
            )
        else:
            table.add_row(
                "Ollama Models",
                "[yellow]Warning[/yellow]",
                "No models found. Run `ollama pull <model>`.",
            )
    else:
        table.add_row(
            "Ollama Models",
            "[dim]Skipped[/dim]",
            "Requires active Ollama service to inspect local models",
        )

    # 5. Hugging Face Token (never print the token value)
    hf_token = get_hf_token()
    if hf_token:
        # Mask length preview without printing secret
        table.add_row(
            "HF_TOKEN",
            "[green]Pass[/green]",
            "Present in environment (value masked)",
        )
    else:
        table.add_row(
            "HF_TOKEN",
            "[yellow]Warning[/yellow]",
            "Not set (optional: needed for HF Inference Providers API)",
        )

    # 6. Privacy & Role Locality (Local vs Cloud)
    try:
        active_cfg = load_config(require_secrets=False)
    except Exception:
        from lathe.config import LatheConfig

        active_cfg = LatheConfig()

    from lathe.llm.providers import detect_provider_from_role

    privacy_mode = active_cfg.settings.privacy
    table.add_row(
        "Privacy Mode",
        "[green]local-only[/green]" if privacy_mode == "local-only" else "[cyan]allow-cloud[/cyan]",
        "Refuses cloud backends" if privacy_mode == "local-only" else "Cloud roles allowed",
    )

    role_entries = [
        ("planner", active_cfg.roles.planner),
        ("coder", active_cfg.roles.coder),
        ("reviewer", active_cfg.get_reviewer()),
        ("router", active_cfg.roles.router),
    ]
    for r_name, r_cfg in role_entries:
        cloud_prov = detect_provider_from_role(r_cfg)
        if cloud_prov is None:
            status_cell = "[green]Local[/green]"
            detail_cell = f"backend={r_cfg.backend}, model={r_cfg.model}"
        elif privacy_mode == "local-only":
            status_cell = f"[yellow]Cloud ({cloud_prov}) · Blocked[/yellow]"
            detail_cell = f"model={r_cfg.model} (falls back to local)"
        else:
            status_cell = f"[cyan]Cloud ({cloud_prov})[/cyan]"
            detail_cell = f"backend={r_cfg.backend}, model={r_cfg.model}"
        table.add_row(f"Role: {r_name}", status_cell, detail_cell)

    console.print(table)


# --- lathe keys subcommands ---


@keys_app.command(name="set")
def keys_set(
    provider: str = typer.Argument(
        ...,
        help="Provider name ('gemini', 'groq', 'openrouter', 'huggingface', or 'custom').",
    ),
) -> None:
    """Store an API key for a cloud provider securely in the OS keychain."""
    from lathe.llm.providers import get_provider, set_api_key

    try:
        spec = get_provider(provider)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    if spec.key_url:
        console.print(f"[dim]Create a key at: {spec.key_url}[/dim]")

    raw_key = typer.prompt(
        f"Enter {spec.display_name} API key (input hidden)",
        hide_input=True,
    ).strip()
    if not raw_key:
        console.print("[red]Error:[/red] API key cannot be empty.")
        raise typer.Exit(code=1)

    try:
        set_api_key(spec.name, raw_key)
    except Exception as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(
        f"[bold green]✓[/bold green] Saved key for [bold]{spec.name}[/bold] in OS keychain."
    )


@keys_app.command(name="list")
def keys_list() -> None:
    """List supported cloud providers and show which API keys are configured (masked)."""
    from lathe.llm.providers import get_key_status, list_providers

    table = Table(title="Cloud Provider API Keys", show_header=True, header_style="bold cyan")
    table.add_column("Provider", style="bold", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Masked Key", no_wrap=True)
    table.add_column("Source", no_wrap=True)
    table.add_column("Env Fallback", style="dim")

    for spec in list_providers():
        is_set, masked, source = get_key_status(spec.name)
        status_str = "[green]Set[/green]" if is_set else "[yellow]Missing[/yellow]"
        table.add_row(spec.name, status_str, masked, source, spec.env_var)

    console.print(table)


@keys_app.command(name="remove")
def keys_remove(
    provider: str = typer.Argument(
        ...,
        help="Provider name ('gemini', 'groq', 'openrouter', 'huggingface', or 'custom').",
    ),
) -> None:
    """Remove a stored API key for a cloud provider from the OS keychain."""
    from lathe.llm.providers import get_provider, remove_api_key

    try:
        spec = get_provider(provider)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    removed = remove_api_key(spec.name)
    if removed:
        console.print(
            f"[bold green]✓[/bold green] Removed keychain API key for [bold]{spec.name}[/bold]."
        )
    else:
        console.print(f"[yellow]No keychain entry found for '{spec.name}'.[/yellow]")

    if os.environ.get(spec.env_var):
        console.print(
            f"[dim]Note: {spec.env_var} is still set in your shell environment.[/dim]"
        )


# --- lathe config subcommands ---


@config_app.command(name="init")
def config_init(
    path: Path | None = typer.Option(
        None,
        "--path",
        "-p",
        help="Target file path to initialize (prompts for global vs project if omitted).",
    ),
    preset: str | None = typer.Option(
        None,
        "--preset",
        help="Preset to preconfigure roles ('qwen', 'gemma', 'mixed', or 'lite').",
    ),
    force: bool = typer.Option(
        False,
        "--force",
        "-f",
        help="Overwrite target file if it already exists.",
    ),
) -> None:
    """Initialize a well-commented lathe.toml configuration file."""
    if path is None:
        use_global = typer.confirm("Create the global config?", default=True)
        target_path = get_global_config_path() if use_global else get_project_config_path()
    else:
        target_path = path

    if target_path.exists() and not force:
        console.print(
            f"[yellow]Warning: '{target_path}' already exists. Use --force to overwrite.[/yellow]"
        )
        raise typer.Exit(code=1)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    if preset:
        from lathe.models.presets import generate_preset_toml, get_preset

        try:
            p_obj = get_preset(preset)
            content = generate_preset_toml(p_obj)
        except ValueError as exc:
            console.print(f"[red]Error:[/red] {exc}")
            raise typer.Exit(code=1) from exc
    else:
        content = COMMENTED_TOML_TEMPLATE

    target_path.write_text(content, encoding="utf-8")
    preset_note = f" with preset '{preset}'" if preset else ""
    console.print(f"[green]Initialized configuration file at '{target_path}'{preset_note}[/green]")


@config_app.command(name="show")
def config_show(
    project_dir: Path | None = typer.Option(
        None,
        "--project-dir",
        "-d",
        help="Project directory containing lathe.toml.",
    ),
) -> None:
    """Display active merged configuration and source status in a Rich tree."""
    try:
        cfg = load_config(project_dir=project_dir, require_secrets=False)
    except ConfigError as err:
        console.print(f"[red]Error loading config:[/red] {err}")
        raise typer.Exit(code=1) from err

    tree = Tree("[bold cyan]Lathe Configuration[/bold cyan]")

    # Settings branch
    settings_node = tree.add("[bold white]Settings[/bold white]")
    settings_node.add(f"mode: [bright_yellow]{cfg.settings.mode}[/bright_yellow]")
    settings_node.add(f"max_agent_steps: [bright_cyan]{cfg.settings.max_agent_steps}[/bright_cyan]")
    settings_node.add(
        f"auto_approve_reads: [bright_green]{cfg.settings.auto_approve_reads}[/bright_green]"
    )
    settings_node.add(f"theme: [magenta]{cfg.settings.theme}[/magenta]")
    blocked_node = settings_node.add("blocked_commands")
    for cmd in cfg.settings.blocked_commands:
        blocked_node.add(f"[red]{cmd}[/red]")

    # Roles branch
    roles_node = tree.add("[bold white]Roles[/bold white]")
    for r_name in ["planner", "coder", "reviewer", "router"]:
        if r_name == "reviewer":
            if cfg.roles.reviewer is None:
                roles_node.add("[dim]reviewer: (inherited from planner)[/dim]")
                continue
            r = cfg.roles.reviewer
        else:
            r = getattr(cfg.roles, r_name)

        r_branch = roles_node.add(
            f"[bold green]{r_name}[/bold green] (backend=[yellow]{r.backend}[/yellow])"
        )
        r_branch.add(f"model: [cyan]{r.model}[/cyan]")
        r_branch.add(f"temperature: [dim]{r.temperature}[/dim]")
        r_branch.add(f"max_tokens: [dim]{r.max_tokens}[/dim]")
        r_branch.add(f"context_window: [dim]{r.context_window}[/dim]")
        if r.base_url:
            r_branch.add(f"base_url: [dim]{r.base_url}[/dim]")

    # Secrets branch (masked)
    secrets_node = tree.add("[bold white]Secrets & Environment[/bold white]")
    hf_token = get_hf_token()
    if hf_token:
        masked = f"{hf_token[:4]}****" if len(hf_token) >= 4 else "****"
        secrets_node.add(f"HF_TOKEN: [green]Present[/green] (masked: {masked})")
    else:
        secrets_node.add("HF_TOKEN: [yellow]Not Set[/yellow] (environment / .env)")

    # Sources branch
    sources_node = tree.add("[bold white]Configuration Sources[/bold white]")
    g_path = get_global_config_path()
    p_path = get_project_config_path(project_dir)
    sources_node.add(
        f"Global (~/.config/lathe/lathe.toml): "
        f"{'[green]Found[/green]' if g_path.is_file() else '[dim]Not Found[/dim]'}"
    )
    sources_node.add(
        f"Project (./lathe.toml): "
        f"{'[green]Found[/green]' if p_path.is_file() else '[dim]Not Found[/dim]'}"
    )

    console.print(tree)


@config_app.command(name="set")
def config_set(
    key: str = typer.Argument(..., help="Dot-notation key (e.g. roles.coder.model)"),
    value: str = typer.Argument(..., help="Value to set"),
    path: Path = typer.Option(
        Path("lathe.toml"),
        "--path",
        "-p",
        help="Target lathe.toml file to modify.",
    ),
) -> None:
    """Set a configuration key in lathe.toml and validate."""
    try:
        set_config_value(key, value, path)
        console.print(f"[green]Updated '{key}' = '{value}' in '{path}'[/green]")
    except ConfigError as err:
        console.print(f"[red]{err}[/red]")
        raise typer.Exit(code=1) from err


async def _stream_ask(prompt: str, role: str, model_override: str | None = None) -> None:
    """Execute streaming query and print live Markdown with performance metrics."""
    import time

    from rich.live import Live
    from rich.markdown import Markdown

    from lathe.llm.base import LLMError
    from lathe.llm.factory import get_client
    from lathe.llm.preflight import PreflightSetupError, check_hf_token_or_recover
    from lathe.llm.types import Message

    cfg = load_config(require_secrets=False)
    try:
        check_hf_token_or_recover(cfg, role_names=[role], console=console)
    except PreflightSetupError as err:
        raise typer.Exit(code=1) from err
    client = get_client(role, config=cfg)
    if model_override:
        client.role_config.model = model_override

    messages = [Message(role="user", content=prompt)]
    accumulated_text = ""
    start_time = time.perf_counter()
    terminal_usage = None

    try:
        with Live(Markdown(""), refresh_per_second=15, console=console) as live:
            async for chunk in client.chat(messages, stream=True):
                if chunk.delta:
                    accumulated_text += chunk.delta
                    live.update(Markdown(accumulated_text))
                if chunk.done and chunk.usage:
                    terminal_usage = chunk.usage

        elapsed = time.perf_counter() - start_time
        if terminal_usage and terminal_usage.completion_tokens > 0:
            tokens = terminal_usage.completion_tokens
            speed = tokens / elapsed if elapsed > 0 else 0.0
            console.print(
                f"\n[dim]─── {tokens} tokens in {elapsed:.2f}s "
                f"({speed:.1f} tokens/sec) · model: {client.role_config.model} ───[/dim]"
            )
        else:
            word_count = len(accumulated_text.split())
            speed = word_count / elapsed if elapsed > 0 else 0.0
            console.print(
                f"\n[dim]─── ~{word_count} words in {elapsed:.2f}s "
                f"({speed:.1f} words/sec) · model: {client.role_config.model} ───[/dim]"
            )
    except LLMError as err:
        console.print(f"[red]LLM Error:[/red] {err}")
        raise typer.Exit(code=1) from err


@app.command(name="ask")
def ask(
    prompt: str = typer.Argument(..., help="Prompt or instruction to query the model with."),
    role: str = typer.Option(
        "coder",
        "--role",
        "-r",
        help="Agent role to query (planner, coder, reviewer, router).",
    ),
    model: str | None = typer.Option(
        None,
        "--model",
        "-m",
        help="Explicit model override.",
    ),
    auto: bool = typer.Option(
        False,
        "--auto",
        help="Auto-approve write tools while still prompting for shell execution.",
    ),
    yolo: bool = typer.Option(
        False,
        "--yolo",
        help="Approve all operations automatically (dangerous; blocklist still enforced).",
    ),
) -> None:
    """Stream a live completion using Rich Markdown, printing tokens and throughput."""
    import asyncio

    if yolo:
        from lathe.safety.permissions import PermissionEngine, PermissionMode

        engine = PermissionEngine(Path.cwd(), mode=PermissionMode.YOLO, console=console)
        engine.emit_yolo_warning()

    asyncio.run(_stream_ask(prompt, role, model_override=model))


@app.command(name="tools")
def tools_cmd(
    name: str | None = typer.Argument(
        None,
        help="Optional tool name to inspect schema and parameters.",
    ),
) -> None:
    """List available agent workspace tools or inspect a specific tool schema."""
    import json

    from rich.syntax import Syntax

    from lathe.tools.registry import default_registry

    if name:
        tool_inst = default_registry.get(name)
        if not tool_inst:
            console.print(f"[red]No tool found named '{name}'.[/red]")
            raise typer.Exit(code=1)

        spec = tool_inst.to_tool_spec()
        console.print(f"\n[bold cyan]Tool:[/bold cyan] [bold green]{spec.name}[/bold green]")
        console.print(f"[bold cyan]Risk Level:[/bold cyan] {tool_inst.risk_level}")
        console.print(f"\n[bold]Description:[/bold]\n{tool_inst.description}\n")
        console.print("[bold]Parameters Schema:[/bold]")
        schema_json = json.dumps(spec.parameters, indent=2)
        console.print(Syntax(schema_json, "json", theme="monokai"))
        return

    table = Table(
        title="Lathe Workspace Tools",
        title_style="bold cyan",
        border_style="bright_blue",
        show_header=True,
        header_style="bold white",
    )
    table.add_column("Tool", style="bold green", width=14)
    table.add_column("Risk", width=10)
    table.add_column("Description", width=55)

    for t in default_registry.list_tools():
        risk_color = (
            "green" if t.risk_level == "read" else "yellow" if t.risk_level == "write" else "red"
        )
        summary = t.description.strip().split("\n")[0]
        table.add_row(t.name, f"[{risk_color}]{t.risk_level}[/{risk_color}]", summary)

    console.print(table)


@app.command(name="tool")
def tool_alias(
    name: str | None = typer.Argument(
        None,
        help="Optional tool name to inspect schema and parameters.",
    ),
) -> None:
    """Alias for 'lathe tools'."""
    tools_cmd(name)


@merge_app.callback(invoke_without_command=True)
def merge_main(
    ctx: typer.Context,
    colab: bool = typer.Option(
        False,
        "--colab",
        help="Generate a Google Colab notebook instead of running locally.",
    ),
    name: str | None = typer.Option(
        None,
        "--name",
        "-n",
        help="Output directory name for the merge in merges/.",
    ),
    preset: bool = typer.Option(
        False,
        "--preset",
        help="Use the start-small preset (Qwen2.5 1.5B Coder + Instruct).",
    ),
) -> None:
    """Run the interactive model merge wizard, or manage merged models."""
    if ctx.invoked_subcommand is not None:
        return

    from lathe.merge.wizard import run_merge_wizard

    use_preset = preset or (
        bool(name)
        and name.lower()
        in ("qwen-1.5b", "qwen", "qwen2.5-1.5b", "start-small", "qwen2.5-1.5b-coder-instruct")
    )
    run_merge_wizard(colab=colab, name=name, preset=use_preset, out_console=console)


@merge_app.command(name="qwen-1.5b")
def merge_qwen_preset(
    colab: bool = typer.Option(
        False,
        "--colab",
        help="Generate a Google Colab notebook instead of running locally.",
    ),
    name: str = typer.Option(
        "qwen2.5-1.5b-coder-instruct",
        "--name",
        "-n",
        help="Output directory name for the merge in merges/.",
    ),
) -> None:
    """Run the start-small preset merge (Qwen2.5 1.5B Coder + Instruct)."""
    from lathe.merge.wizard import run_merge_wizard

    run_merge_wizard(colab=colab, name=name, preset=True, out_console=console)


@merge_app.command(name="push")
def merge_push(
    name: str = typer.Argument(
        ...,
        help="Name of the merge directory in merges/ to push to Hugging Face.",
    ),
    repo_id: str | None = typer.Option(
        None,
        "--repo-id",
        help="Destination Hugging Face repository ID (e.g. username/merged-model).",
    ),
    private: bool = typer.Option(
        True,
        "--private/--public",
        help="Whether to make the Hugging Face repository private (default: private).",
    ),
    yes: bool = typer.Option(
        False,
        "-y",
        "--yes",
        help="Skip confirmation prompt before uploading.",
    ),
) -> None:
    """Upload a merged model from merges/<name> to the Hugging Face Hub."""
    from lathe.merge.hub import push_to_hub

    try:
        push_to_hub(
            name=name,
            repo_id=repo_id,
            private=private,
            interactive=not yes,
            out_console=console,
        )
    except Exception as exc:
        console.print(f"[red]Push failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@merge_app.command(name="gguf")
def merge_gguf(
    name: str = typer.Argument(
        ...,
        help="Name of the merge directory in merges/ to convert and quantize.",
    ),
    quant: str = typer.Option(
        "Q4_K_M",
        "--quant",
        "-q",
        help="Target quantization format (e.g. Q4_K_M, Q5_K_M, Q8_0).",
    ),
    no_probe: bool = typer.Option(
        False,
        "--no-probe",
        help="Skip automatic model capability probing after Ollama creation.",
    ),
) -> None:
    """Convert merged safetensors to GGUF, quantize, create Ollama model, and probe."""
    from lathe.merge.gguf import convert_and_deploy_gguf

    try:
        convert_and_deploy_gguf(
            name=name,
            quant=quant,
            auto_probe=not no_probe,
            out_console=console,
        )
    except Exception as exc:
        console.print(f"[red]GGUF conversion/deployment failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command(name="bench")
def bench_cmd(
    models: list[str] = typer.Argument(
        None,
        help="Optional model names or identifiers to benchmark (default: candidate models).",
    ),
    speed: bool = typer.Option(
        False,
        "--speed",
        "-s",
        help="Run startup and generation latency benchmark measuring version, doctor, TTFT, and tok/s.",
    ),
    preset: list[str] | None = typer.Option(
        None,
        "--preset",
        "-p",
        help=(
            "Model preset names to benchmark (e.g. gemma, qwen, mixed, lite). "
            "Can be specified multiple times."
        ),
    ),
    limit: int | None = typer.Option(
        None,
        "--limit",
        "-l",
        help="Limit number of benchmark tasks to run.",
    ),
    output_dir: str | None = typer.Option(
        None,
        "--output-dir",
        "-o",
        help="Custom directory to save benchmark results JSON.",
    ),
) -> None:
    """Run the Lathe mini-bench evaluation suite across models."""
    if speed:
        from lathe.bench.speed import run_speed_benchmark

        run_speed_benchmark(out_console=console)
        raise typer.Exit(0)

    from lathe.bench.report import (
        generate_benchmark_chart,
        render_benchmark_table,
        save_benchmark_json,
    )
    from lathe.bench.runner import run_benchmark_suite
    from lathe.bench.tasks import ALL_BENCH_TASKS
    from lathe.merge.models import START_SMALL_PRESET

    if preset:
        from lathe.models.presets import get_preset

        target_models: list[str] = []
        for p_name in preset:
            try:
                p_obj = get_preset(p_name)
                if p_obj.coder.model not in target_models:
                    target_models.append(p_obj.coder.model)
            except ValueError as exc:
                console.print(f"[red]Error:[/red] {exc}")
                raise typer.Exit(code=1) from exc
    elif models:
        target_models = list(models)
    else:
        target_models = [
            START_SMALL_PRESET.model_a,
            START_SMALL_PRESET.model_b,
            f"lathe-{START_SMALL_PRESET.name}",
        ]

    tasks = ALL_BENCH_TASKS[:limit] if limit is not None else ALL_BENCH_TASKS

    try:
        suite_res = run_benchmark_suite(models=target_models, tasks=tasks, out_console=console)
        console.print()
        console.print(render_benchmark_table(suite_res))
        json_path = save_benchmark_json(suite_res, output_dir=output_dir)
        console.print(f"\n[bold green]✓ Benchmark metrics saved to:[/bold green] {json_path}")
        chart_path = generate_benchmark_chart(suite_res)
        console.print(f"[bold green]✓ Benchmark chart saved to:[/bold green] {chart_path}\n")
    except Exception as exc:
        console.print(f"[red]Benchmark execution failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc


@app.command(name="serve")
def serve_command(
    port: int = typer.Option(
        7420,
        "--port",
        "-p",
        help="Port to bind the local HTTP/WebSocket server on (127.0.0.1 only).",
    ),
) -> None:
    """Start the local FastAPI/WebSocket API server on 127.0.0.1."""
    try:
        from lathe.server.app import run_server

        run_server(port=port)
    except RuntimeError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


if __name__ == "__main__":
    app()
