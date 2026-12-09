"""Local FastAPI and WebSocket server exposing Lathe orchestration over localhost."""

from __future__ import annotations

from typing import Any

__all__ = ["create_app", "run_server"]


def __getattr__(name: str) -> Any:
    if name in ("create_app", "run_server"):
        from lathe.server import app as _app

        return getattr(_app, name)
    raise AttributeError(f"module 'lathe.server' has no attribute {name!r}")
