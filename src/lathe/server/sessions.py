"""Session orchestration, EventBus -> WebSocket streaming, and interactive approval bridges."""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from datetime import UTC, datetime
from io import StringIO
from pathlib import Path
from typing import Any

from rich.console import Console

from lathe.config import LatheConfig, load_config
from lathe.llm.types import Message
from lathe.memory.sessions import SessionManager
from lathe.orchestrator.agent import Agent
from lathe.orchestrator.dual import DualAgent, Plan
from lathe.orchestrator.events import (
    AgentEvent,
    AgentHaltEvent,
    DiffEvent,
    EventBus,
    FinalAnswerEvent,
    NudgeEvent,
    PlanCreatedEvent,
    PlanRevisedEvent,
    StepDoneEvent,
    StepReviewedEvent,
    StepStartedEvent,
    ThinkingEvent,
    ToolEndEvent,
    ToolStartEvent,
)
from lathe.orchestrator.router import TaskRouter, get_stats_collector, track_client
from lathe.safety.checkpoints import CheckpointManager
from lathe.safety.permissions import PermissionEngine, PermissionMode
from lathe.tools.registry import ToolRegistry


def event_to_ws_dicts(event: AgentEvent) -> list[dict[str, Any]]:
    """Serialize any EventBus event into normalized WebSocket JSON payloads."""
    ts = event.timestamp.isoformat()
    if isinstance(event, ThinkingEvent):
        if event.delta:
            payloads: list[dict[str, Any]] = []
            if event.content == event.delta:
                payloads.append(
                    {
                        "type": "thinking",
                        "content": event.delta,
                        "step_index": event.step_index,
                        "timestamp": ts,
                    }
                )
            payloads.append(
                {
                    "type": "token",
                    "delta": event.delta,
                    "content": event.content,
                    "step_index": event.step_index,
                    "timestamp": ts,
                }
            )
            return payloads
        return [
            {
                "type": "thinking",
                "content": event.content,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, ToolStartEvent):
        return [
            {
                "type": "tool_start",
                "tool_id": event.tool_id,
                "tool_name": event.tool_name,
                "arguments": event.arguments,
                "risk_level": event.risk_level,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, ToolEndEvent):
        return [
            {
                "type": "tool_end",
                "tool_id": event.tool_id,
                "tool_name": event.tool_name,
                "arguments": event.arguments,
                "success": event.result.ok,
                "output": event.result.output,
                "error": event.result.error,
                "duration_ms": event.duration_ms,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, DiffEvent):
        return [
            {
                "type": "diff",
                "path": event.path,
                "diff": event.diff,
                "summary": event.summary,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, PlanCreatedEvent):
        return [
            {
                "type": "plan_created",
                "plan_goal": event.plan_goal,
                "total_steps": event.total_steps,
                "steps": event.steps,
                "risks": event.risks,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, StepReviewedEvent):
        return [
            {
                "type": "review",
                "step_number": event.step_number,
                "step_title": event.step_title,
                "verdict": event.verdict,
                "summary": event.summary,
                "issues": event.issues,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, FinalAnswerEvent):
        return [
            {
                "type": "final",
                "content": event.content,
                "total_steps": event.total_steps,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, AgentHaltEvent):
        return [
            {
                "type": "error",
                "message": event.reason,
                "total_steps": event.total_steps,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, StepStartedEvent):
        return [
            {
                "type": "thinking",
                "content": f"Step {event.step_number}/{event.total_steps}: {event.title}",
                "step_number": event.step_number,
                "total_steps": event.total_steps,
                "title": event.title,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, StepDoneEvent):
        return [
            {
                "type": "thinking",
                "content": f"Completed step {event.step_number}/{event.total_steps}: {event.title}",
                "step_number": event.step_number,
                "total_steps": event.total_steps,
                "success": event.success,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, PlanRevisedEvent):
        return [
            {
                "type": "plan_created",
                "plan_goal": event.explanation,
                "total_steps": event.total_steps,
                "steps": event.remaining_steps,
                "revised": True,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    if isinstance(event, NudgeEvent):
        return [
            {
                "type": "thinking",
                "content": event.message,
                "tool_name": event.tool_name,
                "repetition_count": event.repetition_count,
                "step_index": event.step_index,
                "timestamp": ts,
            }
        ]

    return [
        {
            "type": "thinking",
            "content": str(event),
            "step_index": getattr(event, "step_index", 0),
            "timestamp": ts,
        }
    ]


class ServerSession:
    """In-memory orchestrated session bound to a single workspace folder."""

    def __init__(
        self,
        session_id: str,
        workspace_root: Path,
        config: LatheConfig,
        router_client: Any | None = None,
        coder_client: Any | None = None,
        planner_client: Any | None = None,
        reviewer_client: Any | None = None,
    ) -> None:
        self.session_id = session_id
        self.workspace_root = workspace_root.resolve()
        self.config = config
        self.created_at = datetime.now(UTC).isoformat()
        self.updated_at = self.created_at
        self.console = Console(file=StringIO(), force_terminal=False)
        self.event_bus = EventBus()
        self.event_queues: set[asyncio.Queue[dict[str, Any]]] = set()
        self.pending_permissions: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self.pending_plan_future: asyncio.Future[str] | None = None
        self.messages: list[Message] = []

        self.checkpoint_manager = CheckpointManager(
            workspace_root=self.workspace_root,
            session_id=self.session_id,
            console=self.console,
            prompt_init=False,
        )
        self.session_manager = SessionManager(self.workspace_root)
        self.stats_collector = get_stats_collector(
            session_id=self.session_id,
            workspace_root=self.workspace_root,
        )
        self.permission_engine = PermissionEngine(
            workspace_root=self.workspace_root,
            mode=PermissionMode.DEFAULT,
            async_prompt_handler=self._handle_async_permission,
            console=self.console,
        )

        self.event_bus.subscribe(self._on_event)

        from lathe.llm.factory import get_client

        active_coder = coder_client or get_client("coder", config=self.config, console=self.console)
        active_router = router_client or get_client(
            "router", config=self.config, console=self.console
        )
        tracked_coder = track_client(active_coder, "coder", self.stats_collector)
        tracked_router = track_client(active_router, "router", self.stats_collector)

        self.agent = Agent(
            config=self.config,
            client=tracked_coder,
            permission_engine=self.permission_engine,
            checkpoint_manager=self.checkpoint_manager,
            workspace_root=self.workspace_root,
            event_bus=self.event_bus,
            console=self.console,
        )
        self.chat_agent = Agent(
            config=self.config,
            client=tracked_router,
            tools=ToolRegistry(),
            permission_engine=self.permission_engine,
            checkpoint_manager=self.checkpoint_manager,
            workspace_root=self.workspace_root,
            event_bus=self.event_bus,
            console=self.console,
            include_repomap=False,
        )
        self.dual_agent = DualAgent(
            config=self.config,
            planner_client=planner_client,
            coder_client=tracked_coder,
            reviewer_client=reviewer_client,
            permission_engine=self.permission_engine,
            checkpoint_manager=self.checkpoint_manager,
            workspace_root=self.workspace_root,
            event_bus=self.event_bus,
            console=self.console,
            auto_approve=False,
            async_approval_callback=self._handle_async_plan_approval,
        )
        self.router = TaskRouter(
            config=self.config,
            router_client=tracked_router,
            coder_client=tracked_coder,
            planner_client=planner_client,
            workspace_root=self.workspace_root,
            console=self.console,
            stats_collector=self.stats_collector,
        )

    def broadcast(self, payload: dict[str, Any]) -> None:
        """Push a JSON event dictionary to every connected WebSocket client queue."""
        for q in list(self.event_queues):
            q.put_nowait(payload)

    def _on_event(self, event: AgentEvent) -> None:
        for payload in event_to_ws_dicts(event):
            self.broadcast(payload)

    async def _handle_async_permission(self, payload: dict[str, Any]) -> dict[str, Any]:
        req_id = uuid.uuid4().hex[:12]
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self.pending_permissions[req_id] = fut

        self.broadcast(
            {
                "type": "permission_request",
                "id": req_id,
                **payload,
            }
        )
        try:
            return await fut
        finally:
            self.pending_permissions.pop(req_id, None)

    def resolve_permission(
        self,
        req_id: str,
        decision: str,
        message: str | None = None,
        edited_command: str | None = None,
    ) -> bool:
        """Resolve a pending WebSocket permission_request future."""
        fut = self.pending_permissions.get(req_id)
        if fut is None or fut.done():
            return False
        fut.set_result(
            {
                "decision": decision,
                "message": message,
                "edited_command": edited_command,
            }
        )
        return True

    async def _handle_async_plan_approval(self, _plan: Plan) -> str:
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[str] = loop.create_future()
        self.pending_plan_future = fut
        try:
            return await fut
        finally:
            self.pending_plan_future = None

    def resolve_plan(self, decision: str) -> bool:
        """Resolve a pending WebSocket plan approval future."""
        fut = self.pending_plan_future
        if fut is None or fut.done():
            return False
        fut.set_result(decision)
        return True

    async def run_message(self, text: str) -> str:
        """Execute a user prompt through the session orchestrator and persist state."""
        try:
            current_mode = getattr(self.config.settings, "mode", "auto")
            if current_mode == "dual":
                reply = await self.dual_agent.run(text)
            elif current_mode == "single":
                reply = await self.agent.run(text, messages=self.messages)
            else:
                reply = await self.router.route_and_execute(
                    text,
                    messages=self.messages,
                    agent=self.agent,
                    dual_agent=self.dual_agent,
                    chat_agent=self.chat_agent,
                )
            self.updated_at = datetime.now(UTC).isoformat()
            with contextlib.suppress(Exception):
                self.session_manager.save_session(
                    session_id=self.session_id,
                    messages=self.messages,
                    checkpoints=self.checkpoint_manager.list_checkpoints(),
                    stats=self.stats_collector,
                    mode=current_mode,
                )
            return reply
        except Exception as exc:
            self.broadcast({"type": "error", "message": str(exc)})
            return ""

    def to_summary(self) -> dict[str, Any]:
        """Return JSON-serializable summary of this session."""
        return {
            "session_id": self.session_id,
            "path": str(self.workspace_root),
            "mode": getattr(self.config.settings, "mode", "auto"),
            "privacy": getattr(self.config.settings, "privacy", "local-only"),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "message_count": len(self.messages),
        }


class SessionRegistry:
    """Manages active HTTP/WebSocket sessions across workspace directories."""

    def __init__(
        self,
        default_workspace: Path | None = None,
        client_overrides: dict[str, Any] | None = None,
        config_loader: Any | None = None,
    ) -> None:
        self.default_workspace = (default_workspace or Path.cwd()).resolve()
        self.client_overrides = client_overrides or {}
        self.config_loader = config_loader
        self._sessions: dict[str, ServerSession] = {}

    def create(self, project_path: Path | str) -> ServerSession:
        """Create and register a new ServerSession bound to project_path."""
        root = Path(project_path).resolve()
        if not root.exists() or not root.is_dir():
            raise ValueError(f"Project folder does not exist or is not a directory: {project_path}")

        cfg = (
            self.config_loader(root)
            if self.config_loader is not None
            else load_config(project_dir=root, require_secrets=False)
        )
        sid = uuid.uuid4().hex[:10]
        session = ServerSession(
            session_id=sid,
            workspace_root=root,
            config=cfg,
            router_client=self.client_overrides.get("router"),
            coder_client=self.client_overrides.get("coder"),
            planner_client=self.client_overrides.get("planner"),
            reviewer_client=self.client_overrides.get("reviewer"),
        )
        self._sessions[sid] = session
        return session

    def get(self, session_id: str) -> ServerSession | None:
        """Lookup active session by ID."""
        return self._sessions.get(session_id)

    def list_sessions(self) -> list[dict[str, Any]]:
        """Return active sessions merged with persisted sessions on the default workspace."""
        seen: set[str] = set()
        items: list[dict[str, Any]] = []
        for s in self._sessions.values():
            seen.add(s.session_id)
            items.append(s.to_summary())

        with contextlib.suppress(Exception):
            disk_mgr = SessionManager(self.default_workspace)
            for info in disk_mgr.list_sessions():
                if info.session_id not in seen:
                    items.append(
                        {
                            "session_id": info.session_id,
                            "path": str(self.default_workspace),
                            "mode": info.mode,
                            "created_at": info.created_at,
                            "updated_at": info.updated_at,
                            "message_count": info.message_count,
                        }
                    )
        return items
