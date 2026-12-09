"""Tests for `lathe serve` FastAPI + WebSocket local server (mocked LLMs, TestClient)."""

from __future__ import annotations

import json
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from lathe.config import LatheConfig, RoleConfig, RolesConfig, SettingsConfig
from lathe.llm.base import LLMClient
from lathe.llm.types import Message, StreamChunk, ToolCall, ToolSpec, Usage
from lathe.server.app import LOCAL_BIND_HOST, create_app
from lathe.server.auth import is_localhost_origin


class FakeServerLLM(LLMClient):
    """Deterministic LLM yielding scripted StreamChunks (text or tool calls)."""

    def __init__(self, responses: list[list[StreamChunk]]) -> None:
        super().__init__(role_config=RoleConfig(backend="ollama", model="fake-local"))
        self._responses = list(responses)
        self._idx = 0

    async def chat(
        self,
        messages: list[Message],
        tools: list[ToolSpec] | None = None,
        stream: bool = True,
    ) -> AsyncIterator[StreamChunk]:
        chunks = self._responses[self._idx] if self._idx < len(self._responses) else [
            StreamChunk(delta="Done.", done=True, usage=Usage(prompt_tokens=5, completion_tokens=1, total_tokens=6))
        ]
        self._idx += 1
        for ch in chunks:
            yield ch


def _init_git_repo(repo_dir: Path) -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@lathe.local"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Lathe Test"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    (repo_dir / "hello.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    (repo_dir / "README.md").write_text("# Demo\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo_dir), check=True, capture_output=True)


def _make_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    router_responses: list[list[StreamChunk]] | None = None,
    coder_responses: list[list[StreamChunk]] | None = None,
    planner_responses: list[list[StreamChunk]] | None = None,
    mode: str = "auto",
) -> tuple[Any, str]:
    token = "test-secret-token-12345"
    cfg = LatheConfig(
        settings=SettingsConfig(mode=mode),  # type: ignore[arg-type]
        roles=RolesConfig(
            planner=RoleConfig(backend="ollama", model="fake-planner"),
            coder=RoleConfig(backend="ollama", model="fake-coder"),
            router=RoleConfig(backend="ollama", model="fake-router"),
        ),
    )
    monkeypatch.setattr("lathe.llm.factory.get_capability", lambda _m: {"tool_protocol": "native"})

    clients: dict[str, Any] = {
        "router": FakeServerLLM(router_responses or []),
        "coder": FakeServerLLM(coder_responses or []),
        "planner": FakeServerLLM(planner_responses or []),
    }
    app = create_app(
        token=token,
        default_workspace=tmp_path,
        client_overrides=clients,
        config_loader=lambda _root: cfg,
    )
    return app, token


def test_serve_auth_origin_and_config_masking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Requests enforce session token, reject non-localhost Origin, and mask secrets in /config."""
    assert LOCAL_BIND_HOST == "127.0.0.1"
    assert is_localhost_origin(None) is True
    assert is_localhost_origin("http://localhost:5173") is True
    assert is_localhost_origin("http://127.0.0.1:7420") is True
    assert is_localhost_origin("https://evil.com") is False
    assert is_localhost_origin("http://localhost.evil.com") is False
    assert is_localhost_origin("null") is False

    secret = "hf_super_secret_token_abcd1234"
    monkeypatch.setenv("HF_TOKEN", secret)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_another_secret_9876")

    app, token = _make_app(tmp_path, monkeypatch)
    client = TestClient(app)

    # 1. Missing or wrong token rejected on /health
    assert client.get("/health").status_code == 401
    assert client.get("/health", headers={"Authorization": "Bearer wrong"}).status_code == 401

    # 2. Non-localhost Origin rejected even with valid token
    bad_origin_res = client.get(
        "/health",
        headers={"Authorization": f"Bearer {token}", "Origin": "https://attacker.example"},
    )
    assert bad_origin_res.status_code == 403

    # 3. Valid bearer token + localhost origin succeeds
    ok_res = client.get(
        "/health",
        headers={"Authorization": f"Bearer {token}", "Origin": "http://localhost:3000"},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "ok"

    # 4. Query param token works too & /config masks secrets completely
    cfg_res = client.get(f"/config?token={token}")
    assert cfg_res.status_code == 200
    cfg_text = cfg_res.text
    assert secret not in cfg_text
    assert "gsk_another_secret_9876" not in cfg_text
    assert cfg_res.json()["keys"]["huggingface"]["configured"] is True
    assert "1234" in cfg_res.json()["keys"]["huggingface"]["masked"]


def test_serve_sessions_files_diff_and_undo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """REST endpoints create sessions, enforce project-only /files reads, and expose diff/undo."""
    _init_git_repo(tmp_path)
    app, token = _make_app(tmp_path, monkeypatch)
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}

    # Invalid project folder returns 400
    assert client.post("/sessions", json={"path": str(tmp_path / "does_not_exist")}, headers=headers).status_code == 400

    # Create session
    s_res = client.post("/sessions", json={"path": str(tmp_path)}, headers=headers)
    assert s_res.status_code == 201
    sid = s_res.json()["session_id"]

    list_res = client.get("/sessions", headers=headers)
    assert list_res.status_code == 200
    assert any(s["session_id"] == sid for s in list_res.json()["sessions"])

    # Read-only /files listing and traversal blocking
    files_res = client.get("/files", params={"session_id": sid, "path": ""}, headers=headers)
    assert files_res.status_code == 200
    names = {e["name"] for e in files_res.json()["entries"]}
    assert "hello.py" in names
    assert "README.md" in names

    read_file_res = client.get("/files", params={"session_id": sid, "path": "hello.py"}, headers=headers)
    assert read_file_res.status_code == 200
    assert "return 'hi'" in read_file_res.json()["content"]

    assert client.get("/files", params={"session_id": sid, "path": "../etc/passwd"}, headers=headers).status_code == 403
    assert client.get("/files", params={"session_id": sid, "path": "/etc/passwd"}, headers=headers).status_code == 403

    # Create checkpoint, edit file, verify /diff and /undo
    sess = app.state.registry.get(sid)
    sess.checkpoint_manager.create_checkpoint("initial")
    (tmp_path / "hello.py").write_text("def greet():\n    return 'updated'\n", encoding="utf-8")

    diff_res = client.get(f"/sessions/{sid}/diff", headers=headers)
    assert diff_res.status_code == 200
    assert "+    return 'updated'" in diff_res.json()["diff"]

    undo_res = client.post(f"/sessions/{sid}/undo", headers=headers)
    assert undo_res.status_code == 200
    assert undo_res.json()["restored"] is True
    assert "return 'hi'" in (tmp_path / "hello.py").read_text(encoding="utf-8")


def test_serve_ws_streaming_and_permission_approval_flow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WebSocket requires token, streams EventBus events, and blocks for permission_reply."""
    _init_git_repo(tmp_path)

    coder_responses = [
        [
            StreamChunk(
                tool_call_delta=ToolCall(
                    id="tc1",
                    name="write_file",
                    arguments={"path": "notes.txt", "content": "hello from ws\n"},
                ),
                done=True,
                usage=Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            )
        ],
        [
            StreamChunk(delta="Created ", done=False),
            StreamChunk(
                delta="notes.txt.",
                done=True,
                usage=Usage(prompt_tokens=12, completion_tokens=4, total_tokens=16),
            ),
        ],
    ]

    app, token = _make_app(tmp_path, monkeypatch, coder_responses=coder_responses, mode="single")
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}

    sid = client.post("/sessions", json={"path": str(tmp_path)}, headers=headers).json()["session_id"]

    # Reject WebSocket without token or with bad Origin
    with pytest.raises(Exception):
        with client.websocket_connect(f"/sessions/{sid}/ws"):
            pass

    with pytest.raises(Exception):
        with client.websocket_connect(
            f"/sessions/{sid}/ws?token={token}",
            headers={"Origin": "https://evil.example"},
        ):
            pass

    received_events: list[dict[str, Any]] = []
    with client.websocket_connect(f"/sessions/{sid}/ws?token={token}") as ws:
        ws.send_json({"type": "message", "text": "create notes.txt"})

        while True:
            evt = ws.receive_json()
            received_events.append(evt)
            if evt["type"] == "permission_request":
                assert evt["tool_name"] == "write_file"
                ws.send_json(
                    {
                        "type": "permission_reply",
                        "id": evt["id"],
                        "decision": "allow",
                    }
                )
            elif evt["type"] == "final":
                break

    types = [e["type"] for e in received_events]
    assert "tool_start" in types
    assert "permission_request" in types
    assert "diff" in types
    assert "tool_end" in types
    assert "thinking" in types
    assert "token" in types
    assert "final" in types
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "hello from ws\n"


def test_serve_ws_dual_plan_and_review_events(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WebSocket streams plan_created, accepts plan_reply, and streams review + final."""
    _init_git_repo(tmp_path)
    monkeypatch.setattr("lathe.orchestrator.dual.DualAgent._get_repo_map", lambda self, _t: "hello.py")
    monkeypatch.setattr("lathe.orchestrator.dual.gather_search_results", lambda _r, _t: "")
    monkeypatch.setattr("lathe.orchestrator.dual.run_tests_helper", lambda _r, _c: type("R", (), {"is_success": True, "summary": "ok"})())

    plan_json = json.dumps(
        {
            "goal": "Update hello",
            "steps": [
                {
                    "id": 1,
                    "title": "Add comment",
                    "files_to_read": ["hello.py"],
                    "files_to_change": ["hello.py"],
                    "instructions": "Respond with done",
                    "done_when": "Comment added",
                }
            ],
            "risks": [],
        }
    )
    review_json = json.dumps({"verdict": "approve", "summary": "Looks good.", "issues": []})

    app, token = _make_app(
        tmp_path,
        monkeypatch,
        planner_responses=[[StreamChunk(delta=plan_json, done=True)]],
        coder_responses=[[StreamChunk(delta="Step completed.", done=True)]],
        mode="dual",
    )
    # Inject fake reviewer via session creation override
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {token}"}
    sid = client.post("/sessions", json={"path": str(tmp_path)}, headers=headers).json()["session_id"]
    sess = app.state.registry.get(sid)
    sess.dual_agent.reviewer_client = FakeServerLLM([[StreamChunk(delta=review_json, done=True)]])

    events: list[dict[str, Any]] = []
    with client.websocket_connect(f"/sessions/{sid}/ws?token={token}") as ws:
        ws.send_json({"type": "message", "text": "update hello"})
        while True:
            evt = ws.receive_json()
            events.append(evt)
            if evt["type"] == "plan_created":
                ws.send_json({"type": "plan_reply", "decision": "approve"})
            elif evt["type"] == "final":
                break

    event_types = [e["type"] for e in events]
    assert "plan_created" in event_types
    assert "review" in event_types
    assert "final" in event_types
