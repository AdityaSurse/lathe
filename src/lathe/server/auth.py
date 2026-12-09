"""Authentication token and localhost-only Origin guards for `lathe serve`."""

from __future__ import annotations

import secrets
from urllib.parse import urlsplit

LOCALHOST_HOSTNAMES: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})
LOCALHOST_SCHEMES: frozenset[str] = frozenset({"http", "https", "ws", "wss"})


def generate_session_token() -> str:
    """Generate a cryptographically random per-launch session token."""
    return secrets.token_urlsafe(32)


def verify_token(candidate: str | None, expected: str) -> bool:
    """Verify candidate token against expected token using constant-time comparison."""
    if not candidate or not expected:
        return False
    return secrets.compare_digest(candidate.strip(), expected)


def extract_token(
    authorization: str | None = None,
    x_lathe_token: str | None = None,
    query_token: str | None = None,
) -> str | None:
    """Extract bearer, custom header, or query-parameter authentication token."""
    if authorization:
        parts = authorization.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
    if x_lathe_token and x_lathe_token.strip():
        return x_lathe_token.strip()
    if query_token and query_token.strip():
        return query_token.strip()
    return None


def is_localhost_origin(origin: str | None) -> bool:
    """Return True when Origin header is absent or strictly targets a localhost origin."""
    if origin is None or not origin.strip():
        return True
    cleaned = origin.strip()
    if cleaned.lower() == "null":
        return False
    try:
        parsed = urlsplit(cleaned)
    except Exception:
        return False
    if parsed.scheme.lower() not in LOCALHOST_SCHEMES:
        return False
    hostname = (parsed.hostname or "").lower()
    return hostname in LOCALHOST_HOSTNAMES
