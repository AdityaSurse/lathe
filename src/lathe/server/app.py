"""FastAPI application and uvicorn entrypoint for `lathe serve`."""

from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path
from typing import Any

from lathe import __version__
from lathe.config import load_config
from lathe.server.auth import (
    extract_token,
    generate_session_token,
    is_localhost_origin,
    verify_token,
)
from lathe.server.sessions import SessionRegistry

LOCAL_BIND_HOST = "127.0.0.1"
DEFAULT_SERVE_PORT = 7420


def _masked_config_payload(workspace_root: Path, config_loader: Any | None = None) -> dict[str, Any]:
    """Serialize active configuration with all API keys and secrets masked."""
    from lathe.llm.providers import get_key_status, list_providers

    cfg = (
        config_loader(workspace_root)
        if config_loader is not None
        else load_config(project_dir=workspace_root, require_secrets=False)
    )
    data = cfg.model_dump()

    # Mask any MCP env vars that look sensitive
    mcp_servers = data.get("mcp", {}).get("servers", {})
    for srv in mcp_servers.values():
        env_map = srv.get("env", {})
        for k in list(env_map.keys()):
            env_map[k] = "••••"

    keys_summary: dict[str, dict[str, Any]] = {}
    for spec in list_providers():
        is_set, masked, source = get_key_status(spec.name)
        keys_summary[spec.name] = {
            "configured": is_set,
            "masked": masked,
            "source": source,
        }

    data["keys"] = keys_summary
    return data


def _resolve_read_only_path(root: Path, rel_path: str) -> Path:
    """Strictly validate that rel_path stays inside root without symlink escape."""
    root_resolved = root.resolve()
    raw = (rel_path or "").strip()
    if Path(raw).is_absolute():
        raise PermissionError("Absolute paths are not permitted; pass a path relative to project root.")
    candidate = (root_resolved / raw).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise PermissionError("Path traversal outside the project folder is forbidden.") from exc
    return candidate


def create_app(
    token: str | None = None,
    default_workspace: Path | None = None,
    client_overrides: dict[str, Any] | None = None,
    config_loader: Any | None = None,
) -> Any:
    """Lazily construct and return the secured FastAPI application."""
    from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
    from fastapi.responses import JSONResponse
    from pydantic import BaseModel

    active_token = token or generate_session_token()
    workspace_root = (default_workspace or Path.cwd()).resolve()
    registry = SessionRegistry(
        default_workspace=workspace_root,
        client_overrides=client_overrides,
        config_loader=config_loader,
    )

    class CreateSessionBody(BaseModel):
        path: str

    app = FastAPI(title="Lathe Local Server", version=__version__)
    app.state.token = active_token
    app.state.registry = registry
    app.state.workspace_root = workspace_root

    @app.middleware("http")
    async def security_middleware(request: Request, call_next: Any) -> Any:
        origin = request.headers.get("origin")
        if not is_localhost_origin(origin):
            return JSONResponse(
                status_code=403,
                content={"detail": "Non-localhost Origin header is forbidden."},
            )

        candidate = extract_token(
            authorization=request.headers.get("authorization"),
            x_lathe_token=request.headers.get("x-lathe-token"),
            query_token=request.query_params.get("token"),
        )
        if not verify_token(candidate, active_token):
            return JSONResponse(
                status_code=401,
                content={"detail": "Missing or invalid session token."},
            )

        return await call_next(request)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "host": LOCAL_BIND_HOST,
        }

    @app.get("/config")
    async def get_config(session_id: str | None = None) -> dict[str, Any]:
        target_ws = workspace_root
        if session_id:
            session = registry.get(session_id)
            if session is None:
                raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
            target_ws = session.workspace_root
        return _masked_config_payload(target_ws, config_loader=config_loader)

    @app.get("/sessions")
    async def list_sessions() -> dict[str, Any]:
        return {"sessions": registry.list_sessions()}

    @app.post("/sessions", status_code=201)
    async def create_session(body: CreateSessionBody) -> dict[str, Any]:
        try:
            session = registry.create(body.path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return session.to_summary()

    @app.get("/sessions/{session_id}/diff")
    async def session_diff(session_id: str) -> dict[str, Any]:
        session = registry.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
        return {
            "session_id": session_id,
            "diff": session.checkpoint_manager.get_session_diff(),
        }

    @app.post("/sessions/{session_id}/undo")
    async def session_undo(session_id: str) -> dict[str, Any]:
        session = registry.get(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
        checkpoints = session.checkpoint_manager.list_checkpoints()
        if not checkpoints:
            raise HTTPException(status_code=400, detail="No checkpoints available to undo.")
        latest = checkpoints[-1]
        ok = session.checkpoint_manager.restore(latest.number)
        if not ok:
            raise HTTPException(status_code=500, detail="Failed to restore checkpoint.")
        return {
            "session_id": session_id,
            "restored": True,
            "checkpoint": latest.number,
            "description": latest.description,
        }

    @app.get("/files")
    async def list_or_read_files(
        path: str = Query(default=""),
        session_id: str | None = Query(default=None),
    ) -> dict[str, Any]:
        root = workspace_root
        if session_id:
            session = registry.get(session_id)
            if session is None:
                raise HTTPException(status_code=404, detail=f"Session '{session_id}' not found.")
            root = session.workspace_root

        try:
            target = _resolve_read_only_path(root, path)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        if not target.exists():
            raise HTTPException(status_code=404, detail="Path not found inside project folder.")

        rel = "" if target == root else str(target.relative_to(root))
        if target.is_dir():
            entries: list[dict[str, Any]] = []
            for child in sorted(
                target.iterdir(),
                key=lambda p: (not p.is_dir(), p.name.lower()),
            ):
                if child.name == ".git":
                    continue
                child_rel = str(child.relative_to(root))
                entries.append(
                    {
                        "name": child.name,
                        "path": child_rel,
                        "type": "dir" if child.is_dir() else "file",
                        "size": child.stat().st_size if child.is_file() else 0,
                    }
                )
            return {
                "path": rel or ".",
                "type": "dir",
                "entries": entries,
            }

        try:
            content = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = "<binary file>"
        return {
            "path": rel,
            "type": "file",
            "size": target.stat().st_size,
            "content": content,
        }

    @app.websocket("/sessions/{session_id}/ws")
    async def session_ws(websocket: WebSocket, session_id: str) -> None:
        origin = websocket.headers.get("origin")
        if not is_localhost_origin(origin):
            await websocket.close(code=1008, reason="Forbidden non-localhost Origin.")
            return

        candidate = extract_token(
            authorization=websocket.headers.get("authorization"),
            x_lathe_token=websocket.headers.get("x-lathe-token"),
            query_token=websocket.query_params.get("token"),
        )
        if not verify_token(candidate, active_token):
            await websocket.close(code=1008, reason="Invalid or missing session token.")
            return

        session = registry.get(session_id)
        if session is None:
            await websocket.close(code=1008, reason=f"Session '{session_id}' not found.")
            return

        await websocket.accept()
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        session.event_queues.add(queue)  # type: ignore[arg-type]
        running_tasks: set[asyncio.Task[Any]] = set()

        async def _sender() -> None:
            while True:
                item = await queue.get()
                if item is None:
                    break
                await websocket.send_json(item)

        sender_task = asyncio.create_task(_sender())

        try:
            while True:
                raw_msg = await websocket.receive_json()
                msg_type = str(raw_msg.get("type", "")).strip().lower()

                if msg_type == "message":
                    text = str(raw_msg.get("text", ""))
                    task = asyncio.create_task(session.run_message(text))
                    running_tasks.add(task)
                    task.add_done_callback(running_tasks.discard)

                elif msg_type == "permission_reply":
                    req_id = str(raw_msg.get("id", ""))
                    decision = str(raw_msg.get("decision", "deny"))
                    resolved = session.resolve_permission(
                        req_id=req_id,
                        decision=decision,
                        message=raw_msg.get("message"),
                        edited_command=raw_msg.get("edited_command"),
                    )
                    if not resolved:
                        await queue.put(
                            {
                                "type": "error",
                                "message": f"Unknown or expired permission request '{req_id}'.",
                            }
                        )

                elif msg_type == "plan_reply":
                    decision = str(raw_msg.get("decision", "reject"))
                    if not session.resolve_plan(decision):
                        await queue.put(
                            {
                                "type": "error",
                                "message": "No active plan awaiting approval.",
                            }
                        )

                else:
                    await queue.put(
                        {
                            "type": "error",
                            "message": f"Unknown WebSocket message type '{msg_type}'.",
                        }
                    )

        except WebSocketDisconnect:
            pass
        finally:
            session.event_queues.discard(queue)  # type: ignore[arg-type]
            for t in list(running_tasks):
                t.cancel()
            await queue.put(None)
            with contextlib.suppress(Exception):
                await sender_task

    return app


def run_server(
    port: int = DEFAULT_SERVE_PORT,
    workspace_root: Path | None = None,
    token: str | None = None,
) -> None:
    """Start the local Lathe HTTP/WebSocket server on 127.0.0.1 only."""
    try:
        import uvicorn
        from rich.console import Console
    except ImportError as exc:
        raise RuntimeError(
            "Server dependencies are not installed. Install them with: "
            "`uv tool install 'lathe-agent[ui]'` or `pip install 'lathe-agent[ui]'`."
        ) from exc

    active_token = token or generate_session_token()
    app = create_app(token=active_token, default_workspace=workspace_root)

    con = Console()
    con.print(f"[bold cyan]Lathe Local Server[/bold cyan] listening on http://{LOCAL_BIND_HOST}:{port}")
    con.print(f"[bold green]Session Token:[/bold green] {active_token}")
    con.print("[dim]Pass via header `Authorization: Bearer <token>` or `?token=<token>`.[/dim]")

    uvicorn.run(app, host=LOCAL_BIND_HOST, port=port, log_level="warning")
