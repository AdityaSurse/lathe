"""Tests for backend-agnostic LLM interface, types, Ollama driver, and factory."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from lathe.cli import app
from lathe.config import RoleConfig
from lathe.llm.base import ModelNotFoundError
from lathe.llm.factory import get_client
from lathe.llm.ollama import OllamaClient
from lathe.llm.types import Message, StreamChunk, ToolCall, ToolSpec, Usage

runner = CliRunner()


def test_llm_types() -> None:
    """Verify core domain representations for messages, tools, and usage."""
    msg = Message(role="user", content="Hello world")
    assert msg.role == "user"
    assert msg.content == "Hello world"
    assert msg.tool_calls is None

    spec = ToolSpec(
        name="read_file",
        description="Read file contents",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    )
    ollama_tool = spec.to_ollama_format()
    assert ollama_tool["type"] == "function"
    assert ollama_tool["function"]["name"] == "read_file"

    call = ToolCall(id="call_1", name="read_file", arguments={"path": "main.py"})
    assert call.name == "read_file"
    assert call.arguments["path"] == "main.py"

    usage = Usage(prompt_tokens=10, completion_tokens=20, total_tokens=30, duration_ms=150.0)
    chunk = StreamChunk(delta="def foo():", usage=usage)
    assert chunk.delta == "def foo():"
    assert chunk.usage is not None
    assert chunk.usage.total_tokens == 30


@pytest.mark.asyncio
async def test_ollama_streaming_chat() -> None:
    """Verify Ollama streaming chat yields text deltas and terminal metrics."""
    stream_lines = [
        json.dumps(
            {
                "model": "qwen2.5-coder:7b",
                "message": {"role": "assistant", "content": "Hello "},
                "done": False,
            }
        )
        + "\n",
        json.dumps(
            {
                "model": "qwen2.5-coder:7b",
                "message": {"role": "assistant", "content": "world!"},
                "done": False,
            }
        )
        + "\n",
        json.dumps(
            {
                "model": "qwen2.5-coder:7b",
                "message": {"role": "assistant", "content": ""},
                "done": True,
                "prompt_eval_count": 8,
                "eval_count": 2,
                "total_duration": 50_000_000,
            }
        )
        + "\n",
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        req_data = json.loads(request.content.decode("utf-8"))
        assert req_data["model"] == "qwen2.5-coder:7b"
        assert req_data["stream"] is True
        return httpx.Response(200, content="".join(stream_lines).encode("utf-8"))

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        role_cfg = RoleConfig(backend="ollama", model="qwen2.5-coder:7b")
        client = OllamaClient(role_config=role_cfg, client=mock_http)

        messages = [Message(role="user", content="Say hello")]
        chunks: list[StreamChunk] = []
        async for chunk in client.chat(messages, stream=True):
            chunks.append(chunk)

        assert len(chunks) == 3
        assert chunks[0].delta == "Hello "
        assert chunks[1].delta == "world!"
        assert chunks[2].done is True
        assert chunks[2].usage is not None
        assert chunks[2].usage.completion_tokens == 2
        assert chunks[2].usage.prompt_tokens == 8


@pytest.mark.asyncio
async def test_ollama_complete_accumulation() -> None:
    """Verify complete() consolidates streamed chunks into a single Message."""
    stream_lines = [
        json.dumps(
            {
                "model": "qwen2.5-coder:7b",
                "message": {"role": "assistant", "content": "print('lathe')"},
                "done": False,
            }
        )
        + "\n",
        json.dumps(
            {
                "model": "qwen2.5-coder:7b",
                "message": {"role": "assistant", "content": ""},
                "done": True,
            }
        )
        + "\n",
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content="".join(stream_lines).encode("utf-8"))

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        role_cfg = RoleConfig(backend="ollama", model="qwen2.5-coder:7b")
        client = OllamaClient(role_config=role_cfg, client=mock_http)

        res = await client.complete([Message(role="user", content="Write python print")])
        assert res.role == "assistant"
        assert res.content == "print('lathe')"
        assert res.tool_calls is None


@pytest.mark.asyncio
async def test_ollama_native_tool_calling() -> None:
    """Verify Ollama native tool calls are parsed and populated on the completion message."""
    stream_lines = [
        json.dumps(
            {
                "model": "qwen2.5-coder:7b",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_abc123",
                            "function": {
                                "name": "read_file",
                                "arguments": {"path": "src/lathe/cli.py"},
                            },
                        }
                    ],
                },
                "done": False,
            }
        )
        + "\n",
        json.dumps(
            {
                "model": "qwen2.5-coder:7b",
                "message": {"role": "assistant", "content": ""},
                "done": True,
            }
        )
        + "\n",
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        req_data = json.loads(request.content.decode("utf-8"))
        assert "tools" in req_data
        assert req_data["tools"][0]["function"]["name"] == "read_file"
        return httpx.Response(200, content="".join(stream_lines).encode("utf-8"))

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        role_cfg = RoleConfig(backend="ollama", model="qwen2.5-coder:7b")
        client = OllamaClient(role_config=role_cfg, client=mock_http)

        tools = [
            ToolSpec(
                name="read_file",
                description="Read file",
                parameters={"properties": {"path": {"type": "string"}}},
            )
        ]
        res = await client.complete(
            [Message(role="user", content="Read src/lathe/cli.py")],
            tools=tools,
        )
        assert res.tool_calls is not None
        assert len(res.tool_calls) == 1
        assert res.tool_calls[0].name == "read_file"
        assert res.tool_calls[0].arguments == {"path": "src/lathe/cli.py"}


@pytest.mark.asyncio
async def test_ollama_model_not_found_error() -> None:
    """Verify ModelNotFoundError suggests exact `ollama pull` command."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'missing-model' not found"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        role_cfg = RoleConfig(backend="ollama", model="missing-model")
        client = OllamaClient(role_config=role_cfg, client=mock_http)

        with pytest.raises(ModelNotFoundError) as exc_info:
            async for _ in client.chat([Message(role="user", content="hi")]):
                pass

        err = exc_info.value
        assert "missing-model" in err.model_name
        assert "ollama pull missing-model" in err.suggestion


@pytest.mark.asyncio
async def test_ollama_timeout_and_retry() -> None:
    """Verify OllamaClient automatically retries after connection or timeout errors."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ConnectError("Connection refused by mock")
        # Second attempt succeeds
        line = json.dumps(
            {
                "model": "qwen2.5-coder:7b",
                "message": {"role": "assistant", "content": "Recovered!"},
                "done": True,
            }
        )
        return httpx.Response(200, content=(line + "\n").encode("utf-8"))

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        role_cfg = RoleConfig(backend="ollama", model="qwen2.5-coder:7b")
        client = OllamaClient(
            role_config=role_cfg,
            client=mock_http,
            max_retries=2,
        )

        res = await client.complete([Message(role="user", content="test")])
        assert attempts == 2
        assert res.content == "Recovered!"


def test_factory_get_client(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify factory builds appropriate client classes from role strings."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("lathe.config.get_global_config_path", lambda: tmp_path / "global.toml")
    monkeypatch.chdir(tmp_path)

    coder_client = get_client("coder")
    assert isinstance(coder_client, OllamaClient)
    assert "Qwen2.5-Coder-7B" in coder_client.role_config.model

    router_client = get_client("router")
    assert isinstance(router_client, OllamaClient)
    assert "1.5B" in router_client.role_config.model

    with pytest.raises(ValueError, match="Unknown role 'wizard'"):
        get_client("wizard")  # type: ignore[arg-type]


def test_cli_ask_command(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test `lathe ask` command using a mocked stream."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("lathe.config.get_global_config_path", lambda: tmp_path / "global.toml")
    monkeypatch.chdir(tmp_path)

    async def mock_chat(
        self: Any,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
        stream: bool = True,
    ) -> Any:
        yield StreamChunk(delta="Hello ")
        yield StreamChunk(delta="world!")
        yield StreamChunk(
            done=True,
            usage=Usage(
                prompt_tokens=4,
                completion_tokens=2,
                total_tokens=6,
                duration_ms=100.0,
            ),
        )

    monkeypatch.setattr(OllamaClient, "chat", mock_chat)

    res = runner.invoke(app, ["ask", "Say hello", "--role", "coder"])
    assert res.exit_code == 0
    assert "Hello world!" in res.stdout
    assert "tokens in" in res.stdout
    assert "tokens/sec" in res.stdout


# --- Self-Healing Setup & Ollama URL Tests ---


def test_ollama_url_resolution_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify default 127.0.0.1:11434 URL, OLLAMA_HOST normalization, and localhost fallback."""
    from lathe.llm.preflight import get_localhost_fallback_url, resolve_ollama_base_url

    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    assert resolve_ollama_base_url() == "http://127.0.0.1:11434"

    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:11435/")
    assert resolve_ollama_base_url() == "http://127.0.0.1:11435"

    monkeypatch.setenv("OLLAMA_HOST", "http://my-ollama:11434/")
    assert resolve_ollama_base_url() == "http://my-ollama:11434"

    assert get_localhost_fallback_url("http://localhost:11434") == "http://127.0.0.1:11434"
    assert get_localhost_fallback_url("http://127.0.0.1:11434") is None

    cfg = RoleConfig(backend="ollama", model="qwen2.5-coder:1.5b")
    client = OllamaClient(role_config=cfg)
    assert client.base_url == "http://127.0.0.1:11434"


@pytest.mark.asyncio
async def test_ollama_localhost_retries_once_with_127() -> None:
    """If request to localhost fails with ConnectError, OllamaClient retries once with 127.0.0.1."""
    seen_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(str(request.url))
        if request.url.host == "localhost":
            raise httpx.ConnectError("localhost refused")
        line = json.dumps(
            {
                "model": "m",
                "message": {"role": "assistant", "content": "OK via 127"},
                "done": True,
            }
        )
        return httpx.Response(200, content=(line + "\n").encode("utf-8"))

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as mock_http:
        role_cfg = RoleConfig(backend="ollama", model="m", base_url="http://localhost:11434")
        client = OllamaClient(role_config=role_cfg, client=mock_http, max_retries=0)
        res = await client.complete([Message(role="user", content="ping")])

    assert res.content == "OK via 127"
    assert seen_hosts == [
        "http://localhost:11434/api/chat",
        "http://127.0.0.1:11434/api/chat",
    ]
    assert client.base_url == "http://127.0.0.1:11434"


def test_preflight_ollama_not_running_interactive_and_non_tty() -> None:
    """Preflight offers to start Ollama in TTY, and fails without prompting in non-TTY."""
    from io import StringIO
    from rich.console import Console
    from lathe.llm.preflight import PreflightSetupError, ensure_ollama_and_model_ready

    # Non-TTY must never prompt and must print OS manual instructions
    buf = StringIO()
    con = Console(file=buf, force_terminal=False)
    with pytest.raises(PreflightSetupError, match="Ollama isn't running"):
        ensure_ollama_and_model_ready(
            model="gemma4:e2b",
            console=con,
            interactive_override=False,
            probe_fn=lambda **kw: (False, "http://127.0.0.1:11434", ["http://127.0.0.1:11434"], [], "refused"),
        )

    # Interactive: accept start -> polls -> succeeds
    calls = {"probe": 0, "started": 0}

    def fake_probe(**kw: Any) -> Any:
        calls["probe"] += 1
        if calls["probe"] == 1:
            return (False, "http://127.0.0.1:11434", ["http://127.0.0.1:11434"], [], "refused")
        return (
            True,
            "http://127.0.0.1:11434",
            ["http://127.0.0.1:11434"],
            [{"name": "gemma4:e2b"}],
            "",
        )

    def fake_start(**kw: Any) -> tuple[bool, str]:
        calls["started"] += 1
        return (True, "http://127.0.0.1:11434")

    prompts: list[str] = []
    active_url = ensure_ollama_and_model_ready(
        model="gemma4:e2b",
        console=Console(file=StringIO()),
        interactive_override=True,
        confirm_fn=lambda q: prompts.append(q) or True,
        probe_fn=fake_probe,
        start_fn=fake_start,
    )
    assert active_url == "http://127.0.0.1:11434"
    assert calls["started"] == 1
    assert any("Ollama isn't running. Start it now?" in p for p in prompts)


def test_start_ollama_daemon_os_commands(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify OS-specific Ollama launch commands for macOS, Windows, and Linux."""
    from lathe.llm.preflight import start_ollama_daemon

    launched: list[list[str]] = []

    class DummyPopen:
        def __init__(self, cmd: list[str], **kwargs: Any) -> None:
            launched.append(cmd)

    monkeypatch.setattr("lathe.llm.preflight.subprocess.Popen", DummyPopen)

    # macOS
    ok, _ = start_ollama_daemon(
        platform_name="darwin",
        sleep_fn=lambda _: None,
        probe_fn=lambda **kw: (True, "http://127.0.0.1:11434", [], [], ""),
    )
    assert ok is True
    assert launched[-1] == ["open", "-a", "Ollama"]

    # Windows with ollama app.exe present
    app_exe = tmp_path / "Programs" / "Ollama" / "ollama app.exe"
    app_exe.parent.mkdir(parents=True)
    app_exe.write_text("exe")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    ok, _ = start_ollama_daemon(
        platform_name="win32",
        sleep_fn=lambda _: None,
        probe_fn=lambda **kw: (True, "http://127.0.0.1:11434", [], [], ""),
    )
    assert ok is True
    assert launched[-1] == [str(app_exe)]

    # Windows without ollama app.exe falls back to ollama serve
    app_exe.unlink()
    ok, _ = start_ollama_daemon(
        platform_name="win32",
        sleep_fn=lambda _: None,
        probe_fn=lambda **kw: (True, "http://127.0.0.1:11434", [], [], ""),
    )
    assert ok is True
    assert launched[-1] == ["ollama", "serve"]

    # Linux systemctl fails -> falls back to ollama serve
    class DummyRes:
        returncode = 1

    monkeypatch.setattr("lathe.llm.preflight.subprocess.run", lambda *a, **kw: DummyRes())
    ok, _ = start_ollama_daemon(
        platform_name="linux",
        sleep_fn=lambda _: None,
        probe_fn=lambda **kw: (True, "http://127.0.0.1:11434", [], [], ""),
    )
    assert ok is True
    assert launched[-1] == ["ollama", "serve"]


def test_preflight_missing_model_prompt_and_sharded_guard() -> None:
    """Missing model offers download on Y, prints ollama pull on N, and guards sharded GGUF."""
    from io import StringIO
    from rich.console import Console
    from lathe.llm.preflight import ensure_ollama_and_model_ready

    probe_empty = lambda **kw: (True, "http://127.0.0.1:11434", ["http://127.0.0.1:11434"], [], "")

    # Decline download -> ModelNotFoundError with exact `ollama pull`
    buf_no = StringIO()
    with pytest.raises(ModelNotFoundError) as exc_no:
        ensure_ollama_and_model_ready(
            model="gemma4:e2b",
            console=Console(file=buf_no),
            interactive_override=True,
            confirm_fn=lambda _: False,
            probe_fn=probe_empty,
        )
    assert "ollama pull gemma4:e2b" in buf_no.getvalue()
    assert "ollama pull gemma4:e2b" in exc_no.value.suggestion

    # Accept download -> invokes pull_fn; sharded error triggers bartowski suggestion
    sharded_name = "hf.co/upstream/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M"
    buf_shard = StringIO()

    def failing_pull(_m: str, _u: str) -> None:
        raise RuntimeError("This tag is a sharded GGUF and cannot be pulled directly")

    with pytest.raises(ModelNotFoundError) as exc_shard:
        ensure_ollama_and_model_ready(
            model=sharded_name,
            console=Console(file=buf_shard),
            interactive_override=True,
            confirm_fn=lambda _: True,
            probe_fn=probe_empty,
            pull_fn=failing_pull,
        )
    assert "hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M" in exc_shard.value.suggestion
    assert "bartowski" in buf_shard.getvalue()


def test_hf_missing_token_recovery_switches_to_lite(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing HF_TOKEN offers switching HF role to lite local model without hard ConfigError."""
    from io import StringIO
    from rich.console import Console
    from lathe.config import LatheConfig, RolesConfig
    from lathe.llm.preflight import PreflightSetupError, check_hf_token_or_recover, silence_hf_warnings

    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGING_FACE_HUB_TOKEN", raising=False)
    monkeypatch.chdir(tmp_path)

    global_toml = tmp_path / "global_lathe.toml"
    cfg = LatheConfig(
        roles=RolesConfig(planner=RoleConfig(backend="hf", model="deepseek-ai/DeepSeek-R1"))
    )

    # Non-TTY never prompts and gives recovery instruction
    with pytest.raises(PreflightSetupError, match="lathe setup"):
        check_hf_token_or_recover(
            cfg,
            console=Console(file=StringIO()),
            target_config_path=global_toml,
            interactive_override=False,
        )

    # Interactive choice "1" switches planner to lite local Ollama model and persists it
    ok = check_hf_token_or_recover(
        cfg,
        console=Console(file=StringIO()),
        target_config_path=global_toml,
        interactive_override=True,
        choice_fn=lambda _: "1",
    )
    assert ok is True
    assert cfg.roles.planner.backend == "ollama"
    assert cfg.roles.planner.model == "gemma4:e2b"
    assert cfg.roles.planner.context_window == 8192
    assert 'model = "gemma4:e2b"' in global_toml.read_text(encoding="utf-8")

    # Warning suppression env vars
    silence_hf_warnings()
    import os

    assert os.environ.get("HF_HUB_DISABLE_SYMLINKS_WARNING") == "1"
    assert os.environ.get("HF_HUB_DISABLE_PROGRESS_BARS") == "1"


def test_ollama_keep_alive_default_and_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Ollama requests default to keep_alive='30m' and respect [performance] keep_alive."""
    from lathe.config import LatheConfig, load_config
    from lathe.llm.factory import get_client
    from lathe.llm.types import Message

    cfg_default = LatheConfig()
    assert cfg_default.performance.keep_alive == "30m"
    assert cfg_default.roles.router.max_tokens == 512
    assert cfg_default.roles.coder.max_tokens == 2048
    assert cfg_default.roles.planner.max_tokens == 1536

    client_default = get_client("coder", config=cfg_default)
    assert isinstance(client_default, OllamaClient)
    payload_default = client_default._build_payload([Message(role="user", content="hi")])
    assert payload_default["keep_alive"] == "30m"

    project_toml = tmp_path / "lathe.toml"
    project_toml.write_text('[performance]\nkeep_alive = "15m"\n', encoding="utf-8")
    loaded = load_config(
        project_dir=tmp_path,
        global_path=tmp_path / "missing_global.toml",
        require_secrets=False,
    )
    client_custom = get_client("coder", config=loaded)
    assert isinstance(client_custom, OllamaClient)
    assert client_custom.keep_alive == "15m"
    payload_custom = client_custom._build_payload([Message(role="user", content="hi")])
    assert payload_custom["keep_alive"] == "15m"
