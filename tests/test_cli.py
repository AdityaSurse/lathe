"""Tests for the lathe CLI entry point and commands."""

import pytest
from typer.testing import CliRunner

from lathe import __version__
from lathe.cli import app

runner = CliRunner()


def test_lathe_version() -> None:
    """Verify that `lathe --version` displays the current version and exits with code 0."""
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "lathe version" in result.stdout
    assert __version__ in result.stdout


@pytest.mark.slow
def test_lathe_doctor() -> None:
    """Verify that `lathe doctor` runs diagnostics without unhandled exceptions."""
    result = runner.invoke(app, ["doctor"], input="y\n")
    assert result.exit_code == 0
    assert "Python" in result.stdout
    assert "Git" in result.stdout
    assert "Ollama Service" in result.stdout
    assert "HF_TOKEN" in result.stdout


def test_lathe_tools_command() -> None:
    """Verify that `lathe tools` and `lathe tool` display registered workspace tools."""
    res_tools = runner.invoke(app, ["tools"], input="y\n")
    assert res_tools.exit_code == 0
    assert "Lathe Workspace Tools" in res_tools.stdout
    assert "edit_file" in res_tools.stdout
    assert "read_file" in res_tools.stdout
    assert "git_status" in res_tools.stdout
    assert "git_commit" in res_tools.stdout

    res_tool = runner.invoke(app, ["tool"], input="y\n")
    assert res_tool.exit_code == 0
    assert "Lathe Workspace Tools" in res_tool.stdout

    res_inspect = runner.invoke(app, ["tools", "edit_file"], input="y\n")
    assert res_inspect.exit_code == 0
    assert "Tool: edit_file" in res_inspect.stdout
    assert "Parameters Schema:" in res_inspect.stdout

    res_shell = runner.invoke(app, ["tools", "run_shell"], input="y\n")
    assert res_shell.exit_code == 0
    assert "Tool: run_shell" in res_shell.stdout
    assert "Risk Level: execute" in res_shell.stdout


def test_lathe_yolo_warning_cli() -> None:
    """Verify that --yolo emits the security warning panel."""
    res = runner.invoke(app, ["--yolo", "tools"])
    assert res.exit_code == 0
    assert "WARNING: YOLO mode active" in res.stdout


def test_lathe_dual_option_in_cli_help() -> None:
    """Verify that --dual is listed in lathe CLI help."""
    res = runner.invoke(app, ["--help"])
    assert res.exit_code == 0
    assert "--dual" in res.stdout
    assert "--auto" in res.stdout
    assert "--yolo" in res.stdout


def test_lathe_doctor_url_logic_and_output(monkeypatch: pytest.MonkeyPatch) -> None:
    """lathe doctor uses default 127.0.0.1, respects OLLAMA_HOST, retries localhost, and prints URL."""
    import httpx

    monkeypatch.delenv("OLLAMA_HOST", raising=False)

    # 1. Default URL 127.0.0.1:11434 when reachable
    seen: list[str] = []

    class OkClient:
        def __init__(self, timeout: float = 2.0) -> None:
            pass

        def get(self, url: str, timeout: float = 2.0) -> httpx.Response:
            seen.append(url)
            return httpx.Response(200, json={"models": [{"name": "gemma4:e2b"}]})

        def close(self) -> None:
            pass

    monkeypatch.setattr("lathe.llm.preflight.httpx.Client", OkClient)
    res_ok = runner.invoke(app, ["doctor"])
    assert res_ok.exit_code == 0
    assert seen == ["http://127.0.0.1:11434/api/tags"]
    assert "127.0.0.1:11434" in res_ok.stdout

    # 2. OLLAMA_HOST=localhost:11434 retries once with 127.0.0.1 and prints tried URLs
    monkeypatch.setenv("OLLAMA_HOST", "localhost:11434")
    seen_fallback: list[str] = []

    class FakeClient:
        def __init__(self, timeout: float = 2.0) -> None:
            pass

        def get(self, url: str, timeout: float = 2.0) -> httpx.Response:
            seen_fallback.append(url)
            if "localhost" in url:
                raise httpx.ConnectError("localhost refused")
            return httpx.Response(200, json={"models": [{"name": "gemma4:e2b"}]})

        def close(self) -> None:
            pass

    monkeypatch.setattr("lathe.llm.preflight.httpx.Client", FakeClient)
    res_fb = runner.invoke(app, ["doctor"])
    assert res_fb.exit_code == 0
    assert seen_fallback == [
        "http://localhost:11434/api/tags",
        "http://127.0.0.1:11434/api/tags",
    ]
    assert "127.0.0.1:11434" in res_fb.stdout

    # 3. Unreachable prints tried URL clearly
    class FailingClient:
        def __init__(self, timeout: float = 2.0) -> None:
            pass

        def get(self, url: str, timeout: float = 2.0) -> httpx.Response:
            raise httpx.ConnectError("connection refused")

        def close(self) -> None:
            pass

    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.setattr("lathe.llm.preflight.httpx.Client", FailingClient)
    res_fail = runner.invoke(app, ["doctor"])
    assert res_fail.exit_code == 0
    assert "Not reachable" in res_fail.stdout
    assert "127.0.0.1:11434" in res_fail.stdout
