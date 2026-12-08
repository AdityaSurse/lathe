"""Tests for the interactive first-time setup wizard (`lathe setup`) and first-run hint."""

from __future__ import annotations

import tomllib
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from rich.console import Console
from typer.testing import CliRunner

from lathe.cli import app
from lathe.config import LatheConfig
from lathe.llm.preflight import PreflightSetupError
from lathe.setup_wizard import (
    HardwareInfo,
    detect_hardware,
    get_ollama_install_command,
    recommend_preset,
    run_setup_wizard,
)

runner = CliRunner()


def test_ollama_install_commands_per_os() -> None:
    """Install commands match macOS, Windows, and Linux instructions."""
    cmd_mac, argv_mac = get_ollama_install_command("darwin")
    assert cmd_mac == "brew install --cask ollama"
    assert argv_mac == ["brew", "install", "--cask", "ollama"]

    cmd_win, argv_win = get_ollama_install_command("win32")
    assert cmd_win == "winget install --id Ollama.Ollama -e"
    assert argv_win == ["winget", "install", "--id", "Ollama.Ollama", "-e"]

    cmd_lin, shell_lin = get_ollama_install_command("linux")
    assert cmd_lin == "curl -fsSL https://ollama.com/install.sh | sh"
    assert shell_lin == cmd_lin


def test_detect_hardware_macos_nvidia_and_cpu_only() -> None:
    """detect_hardware identifies Apple Silicon, NVIDIA via nvidia-smi, and none detected."""
    hw_mac = detect_hardware(
        platform_name="darwin",
        machine_arch="arm64",
        total_ram_fn=lambda: 16 * 1024**3,
    )
    assert hw_mac.os_name == "macOS"
    assert hw_mac.has_gpu is True
    assert "Apple Silicon" in hw_mac.gpu_label
    assert hw_mac.total_ram_gb == pytest.approx(16.0)

    class FakeSmiRes:
        returncode = 0
        stdout = "NVIDIA GeForce RTX 4070, 8192 MiB\n"

    hw_nv = detect_hardware(
        platform_name="linux",
        machine_arch="x86_64",
        total_ram_fn=lambda: 16 * 1024**3,
        which_fn=lambda name: "/usr/bin/nvidia-smi" if name == "nvidia-smi" else None,
        run_fn=lambda *a, **kw: FakeSmiRes(),
    )
    assert hw_nv.has_gpu is True
    assert "NVIDIA (NVIDIA GeForce RTX 4070, 8192 MiB)" == hw_nv.gpu_label

    hw_cpu = detect_hardware(
        platform_name="win32",
        machine_arch="AMD64",
        total_ram_fn=lambda: 8 * 1024**3,
        which_fn=lambda _: None,
    )
    assert hw_cpu.has_gpu is False
    assert hw_cpu.gpu_label == "none detected"


def test_recommend_preset_rules() -> None:
    """Under 12 GB or no GPU recommends 'lite'; 12+ GB with GPU recommends 'qwen'."""
    assert (
        recommend_preset(HardwareInfo("macOS", "arm64", 8 * 1024**3, 8.0, "Apple Silicon", True))
        == "lite"
    )
    assert (
        recommend_preset(HardwareInfo("Linux", "x86_64", 16 * 1024**3, 16.0, "none detected", False))
        == "lite"
    )
    assert (
        recommend_preset(HardwareInfo("macOS", "arm64", 16 * 1024**3, 16.0, "Apple Silicon", True))
        == "qwen"
    )
    assert (
        recommend_preset(HardwareInfo("Linux", "x86_64", None, None, "none detected", False))
        == "lite"
    )


def test_setup_wizard_full_flow_writes_global_config(tmp_path: Path) -> None:
    """run_setup_wizard runs all steps cleanly, writes global config, and runs router smoke test."""
    global_cfg = tmp_path / ".config" / "lathe" / "lathe.toml"
    pulled: list[str] = []
    probed: list[str] = []

    async def fake_pull(model: str, base_url: str, console: Any) -> None:
        pulled.append(model)

    async def fake_probe_model(model: str, base_url: str, console: Any) -> str:
        probed.append(model)
        return "native"

    async def fake_smoke(router_cfg: Any, base_url: str) -> str:
        assert base_url == "http://127.0.0.1:11434"
        return "Hello from mocked router!"

    buf = StringIO()
    con = Console(file=buf, width=100, force_terminal=False)

    written = run_setup_wizard(
        console=con,
        platform_name="linux",
        probe_fn=lambda **kw: (True, "http://127.0.0.1:11434", ["http://127.0.0.1:11434"], [], ""),
        hardware_fn=lambda: HardwareInfo("Linux", "x86_64", 8 * 1024**3, 8.0, "none detected", False),
        choice_fn=lambda _opts, default_idx: "1",  # Pick lite (also recommended)
        pull_fn=fake_pull,
        probe_model_fn=fake_probe_model,
        smoke_fn=fake_smoke,
        global_config_path=global_cfg,
        interactive_override=True,
    )

    assert written == global_cfg
    assert global_cfg.exists()
    cfg = LatheConfig.model_validate(tomllib.loads(global_cfg.read_text(encoding="utf-8")))
    assert cfg.settings.mode == "single"
    assert cfg.roles.coder.model == "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M"
    assert cfg.roles.planner.model == "gemma4:e2b"
    assert set(pulled) == {
        "hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M",
        "gemma4:e2b",
    }
    assert set(probed) == set(pulled)

    out = buf.getvalue()
    assert "Lathe Setup Wizard" in out
    assert "Detected Hardware" in out
    assert "cloud" in out
    assert "available in v1.3" in out
    assert "Hello from mocked router!" in out
    assert "Next:" in out
    assert "cd into a project folder and run" in out


def test_setup_wizard_installs_and_starts_missing_ollama_and_cloud_notice(tmp_path: Path) -> None:
    """When Ollama is absent, wizard prints & runs OS install, starts daemon, and handles cloud."""
    install_calls: list[Any] = []
    probe_state = {"calls": 0}

    def fake_probe(**kw: Any) -> Any:
        probe_state["calls"] += 1
        if probe_state["calls"] == 1:
            return (False, "http://127.0.0.1:11434", ["http://127.0.0.1:11434"], [], "refused")
        return (True, "http://127.0.0.1:11434", ["http://127.0.0.1:11434"], [], "")

    class FakeInstallRes:
        returncode = 0

    def fake_install(cmd: Any, **kw: Any) -> Any:
        install_calls.append(cmd)
        return FakeInstallRes()

    buf = StringIO()
    con = Console(file=buf, width=100, force_terminal=False)

    with pytest.raises(PreflightSetupError, match="available in v1.3"):
        run_setup_wizard(
            console=con,
            platform_name="darwin",
            confirm_fn=lambda _q: True,
            probe_fn=fake_probe,
            is_installed_fn=lambda _p: False,
            run_install_fn=fake_install,
            start_fn=lambda **kw: (True, "http://127.0.0.1:11434"),
            hardware_fn=lambda: HardwareInfo("macOS", "arm64", 16 * 1024**3, 16.0, "Apple Silicon", True),
            choice_fn=lambda _opts, _idx: "cloud",
            global_config_path=tmp_path / "lathe.toml",
            interactive_override=True,
        )

    assert install_calls == [["brew", "install", "--cask", "ollama"]]
    assert "brew install --cask ollama" in buf.getvalue()
    assert "available in v1.3" in buf.getvalue()


def test_first_time_hint_and_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """First lathe command prints 'First time? Run `lathe setup`.' once when no global config."""
    monkeypatch.setenv("HOME", str(tmp_path))
    global_cfg = tmp_path / ".config" / "lathe" / "lathe.toml"
    monkeypatch.setattr("lathe.cli.get_global_config_path", lambda: global_cfg)

    # First run without global config prints the hint
    res1 = runner.invoke(app, ["tools"])
    assert res1.exit_code == 0
    assert "First time? Run `lathe setup`." in res1.stdout

    # Second run does NOT repeat the hint
    res2 = runner.invoke(app, ["tools"])
    assert res2.exit_code == 0
    assert "First time? Run `lathe setup`." not in res2.stdout

    # Version is bumped to 1.2.0
    res_ver = runner.invoke(app, ["--version"])
    assert res_ver.exit_code == 0
    assert "1.2.0" in res_ver.stdout
