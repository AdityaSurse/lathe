"""Query local Ollama instance for pulled models and cross-reference with role assignments."""

from typing import Any

import httpx

from lathe.config import LatheConfig, load_config
from lathe.llm.preflight import (
    DEFAULT_OLLAMA_BASE_URL,
    get_localhost_fallback_url,
    resolve_ollama_base_url,
)
from lathe.models.ram import format_bytes


def _models_match(model_a: str, model_b: str) -> bool:
    """Check if two model identifiers refer to the same model."""

    def _variants(name: str) -> set[str]:
        n = name.strip().lower()
        vals = {n}
        if n.startswith("hf.co/"):
            vals.add(n[6:])
        if ":" not in n:
            vals.add(f"{n}:latest")
            if n.startswith("hf.co/"):
                vals.add(f"{n[6:]}:latest")
        return vals

    return bool(_variants(model_a) & _variants(model_b))


async def get_local_ollama_models(
    base_url: str = DEFAULT_OLLAMA_BASE_URL,
    client: httpx.AsyncClient | None = None,
    config: LatheConfig | None = None,
) -> list[dict[str, Any]]:
    """Fetch installed Ollama models and correlate with configured roles."""
    cfg = config or load_config(require_secrets=False)
    owns_client = client is None
    http_client = client or httpx.AsyncClient(timeout=10.0)
    resolved = resolve_ollama_base_url(base_url)
    urls_to_try = [resolved]
    fallback = get_localhost_fallback_url(resolved)
    if fallback and fallback not in urls_to_try:
        urls_to_try.append(fallback)

    try:
        resp = None
        for idx, target_base in enumerate(urls_to_try):
            url = f"{target_base.rstrip('/')}/api/tags"
            try:
                resp = await http_client.get(url)
                break
            except (httpx.ConnectError, httpx.TimeoutException):
                if idx < len(urls_to_try) - 1:
                    continue
                raise

        if resp is None or resp.status_code != 200:
            return []

        data = resp.json()
        models = data.get("models", [])
        results: list[dict[str, Any]] = []

        for m in models:
            name = m.get("name", "")
            size = m.get("size", 0)
            modified = m.get("modified_at", "")
            roles: list[str] = []

            for r_name, r_cfg in [
                ("planner", cfg.roles.planner),
                ("coder", cfg.roles.coder),
                ("router", cfg.roles.router),
            ]:
                if _models_match(name, r_cfg.model):
                    roles.append(r_name)

            if (
                cfg.roles.reviewer
                and _models_match(name, cfg.roles.reviewer.model)
                and "planner" not in roles
            ):
                roles.append("reviewer")

            results.append(
                {
                    "name": name,
                    "size": size,
                    "size_formatted": format_bytes(size),
                    "modified_at": modified,
                    "roles": roles,
                }
            )

        return results
    finally:
        if owns_client:
            await http_client.aclose()
