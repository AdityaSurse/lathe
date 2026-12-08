"""Tests for lathe.ui: theme, banner, status bar, completer, slash commands, and REPL."""

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document
from rich.console import Console

from lathe import __version__
from lathe.config import LatheConfig, RoleConfig
from lathe.llm.types import StreamChunk, Usage
from lathe.ui.banner import print_startup_banner
from lathe.ui.commands import (
    SlashCommand,
    SlashCommandRegistry,
    handle_checkpoints,
    handle_clear,
    handle_diff,
    handle_exit,
    handle_help,
    handle_mode,
    handle_model,
    handle_restore,
    handle_tokens,
    handle_undo,
)
from lathe.ui.completer import LatheCompleter
from lathe.ui.repl import _stream_chat_turn, get_history_file_path
from lathe.ui.status import (
    SessionStats,
    get_git_branch,
    get_repo_name,
    render_status_toolbar,
)
from lathe.ui.theme import LATHE_THEME, PRIMARY, SECONDARY, get_console


def test_theme_and_console() -> None:
    """Console must be configured with Lathe palette theme."""
    console = get_console()
    assert console is not None
    assert "lathe.primary" in LATHE_THEME.styles
    assert PRIMARY == "#38bdf8"
    assert SECONDARY == "#818cf8"


def test_startup_banner() -> None:
    """Startup banner must print ASCII logo, version, and active models."""
    console = Console(record=True)
    cfg = LatheConfig(
        roles={
            "coder": RoleConfig(backend="ollama", model="test-coder"),
            "planner": RoleConfig(backend="hf", model="test-planner"),
            "router": RoleConfig(backend="ollama", model="test-router"),
        }
    )
    print_startup_banner(cfg, console=console)
    output = console.export_text()

    assert "Turn prompts into code. Locally." in output
    assert f"Lathe v{__version__}" in output
    assert "test-coder" in output
    assert "test-planner" in output
    assert "test-router" in output
    assert "/help" in output


def test_session_stats_and_status_toolbar() -> None:
    """SessionStats must accumulate token counts and render formatted HTML toolbar."""
    stats = SessionStats()
    assert stats.total_tokens == 0

    stats.add_usage(Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15))
    stats.add_usage(Usage(prompt_tokens=20, completion_tokens=10, total_tokens=30))

    assert stats.prompt_tokens == 30
    assert stats.completion_tokens == 15
    assert stats.total_tokens == 45
    assert stats.request_count == 2

    cfg = LatheConfig(
        roles={
            "coder": RoleConfig(backend="ollama", model="hf.co/bartowski/Qwen2.5-Coder:Q4_K_M"),
            "planner": RoleConfig(backend="hf", model="deepseek-ai/DeepSeek-R1"),
        }
    )
    toolbar = render_status_toolbar(cfg, stats)
    html_text = toolbar.value
    assert "repo:" in html_text
    assert "git:" in html_text
    assert "mode:" in html_text
    assert "coder:" in html_text
    assert "45" in html_text


def test_git_branch_and_repo_name(tmp_path: Path) -> None:
    """get_git_branch and get_repo_name must identify repo details."""
    repo_name = get_repo_name(tmp_path)
    assert repo_name == tmp_path.name

    # tmp_path has no git, should report no-git
    branch = get_git_branch(tmp_path)
    assert branch in ("no-git", "detached", "main", "master")


def test_completer_slash_commands() -> None:
    """LatheCompleter must suggest registered slash commands."""
    completer = LatheCompleter()
    doc = Document(text="/m", cursor_position=2)
    completions = list(completer.get_completions(doc, CompleteEvent()))

    texts = [c.text for c in completions]
    assert "/model" in texts
    assert "/mode" in texts
    assert "/help" not in texts


def test_completer_at_file_paths(tmp_path: Path) -> None:
    """LatheCompleter must autocomplete file and directory paths with @ prefix."""
    (tmp_path / "main.py").write_text("print(1)")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "index.ts").write_text("console.log(1)")

    completer = LatheCompleter(workspace_root=tmp_path)

    # Autocomplete @m -> @main.py
    doc1 = Document(text="check @m", cursor_position=8)
    res1 = list(completer.get_completions(doc1, CompleteEvent()))
    assert len(res1) == 1
    assert res1[0].text == "@main.py"

    # Autocomplete @src/ -> @src/index.ts
    doc2 = Document(text="open @src/", cursor_position=10)
    res2 = list(completer.get_completions(doc2, CompleteEvent()))
    assert len(res2) == 1
    assert res2[0].text == "@src/index.ts"


def test_slash_command_registry() -> None:
    """SlashCommandRegistry must register, list, and dispatch commands."""
    reg = SlashCommandRegistry()
    mock_handler = MagicMock(return_value=True)
    cmd = SlashCommand(
        name="/test",
        description="Test command",
        usage="/test [arg]",
        handler=mock_handler,
    )
    reg.register(cmd)

    assert reg.get("/test") == cmd
    assert reg.get("/TEST") == cmd
    assert len(reg.list_commands()) == 1

    cfg = LatheConfig()
    stats = SessionStats()
    console = Console()

    res = reg.execute("/test arg1 arg2", cfg, stats, console)
    assert res is True
    mock_handler.assert_called_once_with(["arg1", "arg2"], cfg, stats, console)


def test_builtin_slash_commands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test built-in slash command handlers: help, model, mode, clear, tokens, exit."""
    fake_toml = tmp_path / "lathe.toml"
    fake_toml.write_text("[roles.coder]\nbackend = 'ollama'\nmodel = 'old'\n")
    monkeypatch.setattr("lathe.ui.commands.get_project_config_path", lambda: fake_toml)

    cfg = LatheConfig()
    stats = SessionStats(prompt_tokens=100, completion_tokens=50, total_tokens=150, request_count=3)
    console = Console(record=True)

    # /help
    assert handle_help([], cfg, stats, console) is True
    assert "Lathe Slash Commands" in console.export_text()

    # /mode
    assert handle_mode(["dual"], cfg, stats, console) is True
    assert cfg.settings.mode == "dual"
    assert handle_mode(["single"], cfg, stats, console) is True
    assert cfg.settings.mode == "single"

    # /model
    assert handle_model(["coder", "custom-coder:7b"], cfg, stats, console) is True
    assert cfg.roles.coder.model == "custom-coder:7b"

    # /clear
    assert handle_clear([], cfg, stats, console) is True

    # /tokens
    assert handle_tokens([], cfg, stats, console) is True
    assert "Session Token Consumption" in console.export_text()

    # /checkpoints & /undo & /diff & /restore handlers execute gracefully
    assert handle_checkpoints([], cfg, stats, console) is True
    assert handle_undo([], cfg, stats, console) is True
    assert handle_diff([], cfg, stats, console) is True
    assert handle_restore(["1"], cfg, stats, console) is True

    # /exit returns False to break REPL loop
    assert handle_exit([], cfg, stats, console) is False


@pytest.mark.asyncio
async def test_repl_stream_chat_turn() -> None:
    """_stream_chat_turn must stream deltas, accumulate text, and record token usage."""

    class MockClient:
        def __init__(self) -> None:
            self.role_config = RoleConfig(backend="ollama", model="test-coder")

        async def chat(self, messages: Any, stream: bool = True) -> Any:
            yield StreamChunk(delta="Hello ", done=False)
            yield StreamChunk(delta="world!", done=False)
            yield StreamChunk(
                done=True,
                finish_reason="stop",
                usage=Usage(prompt_tokens=5, completion_tokens=2, total_tokens=7),
            )

    client = MockClient()
    stats = SessionStats()
    console = Console(record=True)
    messages = []

    result = await _stream_chat_turn(client, messages, stats, console)
    assert result == "Hello world!"
    assert stats.total_tokens == 7
    assert stats.request_count == 1
    assert "test-coder" in console.export_text()


def test_history_file_path() -> None:
    """get_history_file_path must point to ~/.config/lathe/history."""
    path = get_history_file_path()
    assert path.name == "history"
    assert path.parent.name == "lathe"


def test_repl_background_indexing_after_banner_nonblocking(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Repo map and semantic index build in background after banner without blocking prompt."""
    import threading
    from types import SimpleNamespace

    import lathe.ui.repl as repl_mod
    from lathe.config import LatheConfig, RoleConfig, RolesConfig

    events: list[str] = []
    release_bg = threading.Event()
    bg_finished = threading.Event()
    captured_threads: list[threading.Thread] = []

    cfg = LatheConfig(
        roles=RolesConfig(
            planner=RoleConfig(backend="ollama", model="test-p"),
            coder=RoleConfig(backend="ollama", model="test-c"),
            reviewer=RoleConfig(backend="ollama", model="test-r"),
            router=RoleConfig(backend="ollama", model="test-rt"),
        )
    )
    console = Console(record=True)

    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(repl_mod, "get_history_file_path", lambda: tmp_path / "history")
    monkeypatch.setattr(repl_mod, "get_console", lambda: console)
    monkeypatch.setattr(
        repl_mod,
        "print_startup_banner",
        lambda *_a, **_kw: events.append("banner"),
    )
    monkeypatch.setattr("lathe.llm.preflight.check_hf_token_or_recover", lambda *_a, **_kw: None)
    monkeypatch.setattr("lathe.safety.guard.check_is_project_folder", lambda *_a, **_kw: (True, None))
    monkeypatch.setattr(
        repl_mod,
        "get_checkpoint_manager",
        lambda *_a, **_kw: SimpleNamespace(session_id="test-sess", list_checkpoints=lambda: []),
    )

    class FakeRepoMap:
        def __init__(self, workspace_root: Any = None, token_budget: int = 2048) -> None:
            pass

        def get_repo_map(self) -> str:
            events.append("repomap_start")
            release_bg.wait(timeout=2.0)
            return "map"

    class FakeCodeIndex:
        def __init__(self, workspace_root: Any = None) -> None:
            pass

        def refresh(self) -> dict[str, int]:
            events.append("index_refresh")
            bg_finished.set()
            return {}

    monkeypatch.setattr("lathe.context.repomap.RepoMap", FakeRepoMap)
    monkeypatch.setattr("lathe.context.index.CodeIndex", FakeCodeIndex)

    orig_start_bg = repl_mod._start_background_indexing

    def _wrapped_bg(ws: Path, c: Any, s: SessionStats) -> threading.Thread:
        events.append("bg_started")
        t = orig_start_bg(ws, c, s)
        captured_threads.append(t)
        return t

    monkeypatch.setattr(repl_mod, "_start_background_indexing", _wrapped_bg)

    class FakePromptSession:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        def prompt(self, _text: str) -> str:
            events.append("prompt")
            raise EOFError()

    monkeypatch.setattr(repl_mod, "PromptSession", FakePromptSession)

    repl_mod.run_repl(config=cfg)
    # Prompt returned while background indexing was still waiting on release_bg
    assert events.index("banner") < events.index("bg_started") < events.index("prompt")
    release_bg.set()
    assert bg_finished.wait(timeout=2.0)
    captured_threads[0].join(timeout=2.0)
    assert "repomap_start" in events
    assert "index_refresh" in events


def test_repl_home_guard_chat_only_skips_indexing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Non-project folder skips repo map & index, prints warning, and routes turns to chat_agent."""
    from types import SimpleNamespace

    import lathe.ui.repl as repl_mod
    from lathe.config import LatheConfig, RoleConfig, RolesConfig

    cfg = LatheConfig(
        roles=RolesConfig(
            planner=RoleConfig(backend="ollama", model="test-p"),
            coder=RoleConfig(backend="ollama", model="test-c"),
            reviewer=RoleConfig(backend="ollama", model="test-r"),
            router=RoleConfig(backend="ollama", model="test-rt"),
        )
    )
    console = Console(record=True)
    bg_called = False
    chat_calls: list[str] = []
    agent_calls: list[str] = []

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(repl_mod, "get_history_file_path", lambda: tmp_path / "history")
    monkeypatch.setattr(repl_mod, "get_console", lambda: console)
    monkeypatch.setattr(repl_mod, "print_startup_banner", lambda *_a, **_kw: None)
    monkeypatch.setattr("lathe.llm.preflight.check_hf_token_or_recover", lambda *_a, **_kw: None)
    monkeypatch.setattr(
        "lathe.safety.guard.check_is_project_folder",
        lambda *_a, **_kw: (False, "Not in a project folder — cd into a project for full features."),
    )
    monkeypatch.setattr(
        repl_mod,
        "get_checkpoint_manager",
        lambda *_a, **_kw: SimpleNamespace(session_id="test-sess", list_checkpoints=lambda: []),
    )

    def _fail_bg(*_a: Any, **_kw: Any) -> None:
        nonlocal bg_called
        bg_called = True

    monkeypatch.setattr(repl_mod, "_start_background_indexing", _fail_bg)

    class FakeAgent:
        def __init__(self, *_a: Any, tools: Any = None, **_kw: Any) -> None:
            self.is_chat = tools is not None
            self.event_bus = SimpleNamespace(subscribe=lambda *_a: None)
            self.tools = SimpleNamespace(register=lambda *_a: None)

        async def run(self, task: str, messages: Any = None) -> str:
            if self.is_chat:
                chat_calls.append(task)
            else:
                agent_calls.append(task)
            return "ok"

    monkeypatch.setattr("lathe.orchestrator.agent.Agent", FakeAgent)
    monkeypatch.setattr("lathe.ui.agent_view.TerminalAgentUI.attach", lambda *_a: None)

    inputs = iter(["hello there"])

    class FakePromptSession:
        def __init__(self, *_a: Any, **_kw: Any) -> None:
            pass

        def prompt(self, _text: str) -> str:
            try:
                return next(inputs)
            except StopIteration:
                raise EOFError() from None

    monkeypatch.setattr(repl_mod, "PromptSession", FakePromptSession)

    repl_mod.run_repl(config=cfg)
    assert bg_called is False
    assert chat_calls == ["hello there"]
    assert agent_calls == []
    assert "Not in a project folder — cd into a project for full features." in console.export_text()


def test_router_warmup_shows_status_and_sends_one_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """Router warm-up runs in background with max_tokens=1 and shows 'warming up…' until done."""
    import threading

    import lathe.ui.repl as repl_mod
    from lathe.config import LatheConfig
    from lathe.llm.types import StreamChunk
    from lathe.ui.status import render_status_toolbar

    cfg = LatheConfig()
    stats = SessionStats()
    started = threading.Event()
    allow_finish = threading.Event()
    seen_max_tokens: list[int] = []

    class FakeWarmupClient:
        def __init__(self, role_cfg: Any) -> None:
            self.role_config = role_cfg
            self._preflight_done = False
            self.max_retries = 2
            self.timeout = 60.0

        async def chat(self, _messages: Any, stream: bool = True) -> Any:
            seen_max_tokens.append(self.role_config.max_tokens)
            started.set()
            allow_finish.wait(timeout=2.0)
            yield StreamChunk(delta="hi", done=True)

    monkeypatch.setattr(
        "lathe.llm.factory.get_client",
        lambda role_cfg, config=None: FakeWarmupClient(role_cfg),
    )

    thread = repl_mod._start_router_warmup(cfg, stats)
    assert started.wait(timeout=2.0)
    assert stats.status_message == "warming up…"
    toolbar = render_status_toolbar(cfg, stats)
    assert "warming up…" in toolbar.value

    allow_finish.set()
    thread.join(timeout=2.0)
    assert seen_max_tokens == [1]
    assert stats.status_message is None


def test_speed_slash_command() -> None:
    """/speed displays TTFT and tokens/sec of the last answer (or empty-state hint)."""
    from lathe.config import LatheConfig
    from lathe.orchestrator.router import StatsCollector, set_stats_collector
    from lathe.ui.commands import handle_speed

    cfg = LatheConfig()
    stats = SessionStats()
    set_stats_collector(StatsCollector(session_id="speed_empty"))

    console_empty = Console(record=True, width=100)
    assert handle_speed([], cfg, stats, console_empty) is True
    assert "No answer speed metrics recorded yet" in console_empty.export_text()

    stats.record_answer_speed(
        ttft_s=0.145,
        tokens_per_second=48.3,
        output_tokens=120,
        duration_s=2.48,
        model="gemma4:e2b",
    )
    console_val = Console(record=True, width=100)
    assert handle_speed([], cfg, stats, console_val) is True
    out = console_val.export_text()
    assert "Last Answer Speed" in out
    assert "145 ms" in out
    assert "48.3 tok/s" in out
    assert "gemma4:e2b" in out


def test_privacy_command_and_status_bar_indicator() -> None:
    """/privacy toggles mode and status toolbar shows lock+'local' or cloud+provider name."""
    from lathe.config import LatheConfig, RoleConfig, RolesConfig
    from lathe.ui.commands import handle_privacy
    from lathe.ui.status import render_status_toolbar

    # 1. Local config shows lock + local
    cfg_local = LatheConfig()
    stats = SessionStats()
    bar_local = render_status_toolbar(cfg_local, stats)
    assert "🔒 local" in bar_local.value

    # 2. Hybrid/cloud config with allow-cloud shows cloud + provider name
    cfg_cloud = LatheConfig(
        roles=RolesConfig(
            planner=RoleConfig(
                backend="openai_compat",
                model="gemini-2.5-pro",
                provider="gemini",
                base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            )
        )
    )
    assert cfg_cloud.settings.privacy == "allow-cloud"
    bar_cloud = render_status_toolbar(cfg_cloud, stats)
    assert "☁️ gemini" in bar_cloud.value

    # 3. /privacy local-only updates config and flips toolbar to lock + local
    con = Console(record=True, width=100)
    assert handle_privacy(["local-only"], cfg_cloud, stats, con) is True
    assert cfg_cloud.settings.privacy == "local-only"
    assert "🔒 local" in render_status_toolbar(cfg_cloud, stats).value

    # 4. /privacy allow-cloud restores cloud indicator
    assert handle_privacy(["allow-cloud"], cfg_cloud, stats, con) is True
    assert cfg_cloud.settings.privacy == "allow-cloud"
    assert "☁️ gemini" in render_status_toolbar(cfg_cloud, stats).value

    # 5. Invalid privacy arg returns error message cleanly
    assert handle_privacy(["invalid"], cfg_cloud, stats, con) is True
    assert "Invalid privacy mode" in con.export_text()
