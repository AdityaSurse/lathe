"""Factory module resolving and constructing LLM client backends from configuration."""

import os
from typing import Any, Literal

import httpx

from lathe.config import LatheConfig, RoleConfig, RolesConfig, get_hf_token, load_config
from lathe.llm.base import LLMClient
from lathe.llm.hf import HFClient
from lathe.llm.ollama import OllamaClient
from lathe.llm.openai_compat import OpenAICompatClient
from lathe.llm.preflight import resolve_ollama_base_url
from lathe.models.capabilities import get_capability

RoleName = Literal["planner", "coder", "reviewer", "router"]


def resolve_local_fallback_role(
    role_name: str = "coder",
    config: LatheConfig | None = None,
) -> RoleConfig:
    """Return a local Ollama RoleConfig for fallback when cloud backends are refused."""
    from lathe.llm.providers import detect_provider_from_role

    if config is not None:
        for candidate in (
            config.roles.coder,
            config.roles.router,
            config.roles.planner,
            config.get_reviewer(),
        ):
            if candidate.backend == "ollama" and detect_provider_from_role(candidate) is None:
                return candidate.model_copy()

    defaults = RolesConfig()
    key = role_name.lower()
    if key == "planner":
        return defaults.planner.model_copy()
    if key == "router":
        return defaults.router.model_copy()
    if key == "reviewer":
        return defaults.get_reviewer().model_copy()
    return defaults.coder.model_copy()


def get_client(
    role: str | RoleConfig,
    config: LatheConfig | None = None,
    client: Any | None = None,
    console: Any | None = None,
) -> LLMClient:
    """Build and return the appropriate LLMClient based on role configuration.

    Args:
        role: Name of the role ("planner", "coder", "reviewer", "router") or RoleConfig instance.
        config: Optional LatheConfig to read roles from. If None, loads active configuration.
        client: Optional httpx.AsyncClient override (used primarily for test mocking).
        console: Optional Rich Console for notices/warnings.

    Returns:
        Configured LLMClient instance.
    """
    resolved_config = config
    role_label = role if isinstance(role, str) else (role.provider or role.backend)
    if isinstance(role, str):
        cfg = config or load_config(require_secrets=False)
        resolved_config = cfg
        role_lower = role.lower()
        if role_lower == "planner":
            role_config = cfg.roles.planner
        elif role_lower == "coder":
            role_config = cfg.roles.coder
        elif role_lower == "router":
            role_config = cfg.roles.router
        elif role_lower == "reviewer":
            role_config = cfg.get_reviewer()
        else:
            raise ValueError(
                f"Unknown role '{role}'. Must be one of: 'planner', 'coder', 'reviewer', 'router'."
            )
    else:
        role_config = role

    # Enforce privacy="local-only": refuse cloud backends and fall back to local Ollama
    from lathe.llm.providers import detect_provider_from_role

    cloud_provider = detect_provider_from_role(role_config)
    if cloud_provider is not None:
        if resolved_config is None:
            try:
                resolved_config = load_config(require_secrets=False)
            except Exception:
                resolved_config = None
        if resolved_config is not None and resolved_config.settings.privacy == "local-only":
            fallback_role = resolve_local_fallback_role(
                role if isinstance(role, str) else "coder",
                config=resolved_config,
            )
            from rich.console import Console

            out = console or Console()
            out.print(
                f"[yellow]Privacy is 'local-only': refusing cloud provider '{cloud_provider}' "
                f"for '{role_label}'. Falling back to local Ollama model '{fallback_role.model}'.[/yellow]"
            )
            role_config = fallback_role

    # Check cached capabilities to automatically select tool protocol
    capability = get_capability(role_config.model)
    if capability:
        proto = capability.get("tool_protocol")
        if proto == "native":
            role_config.supports_tools = True
        elif proto in ("json_fallback", "none"):
            role_config.supports_tools = False

    if role_config.backend == "ollama":
        base_url = resolve_ollama_base_url(role_config.base_url)
        keep_alive = resolved_config.performance.keep_alive if resolved_config is not None else "30m"
        return OllamaClient(
            role_config=role_config,
            base_url=base_url,
            keep_alive=keep_alive,
            client=client if isinstance(client, httpx.AsyncClient) else None,
        )

    if role_config.backend == "hf":
        token = get_hf_token()
        return HFClient(
            role_config=role_config,
            token=token,
            provider=role_config.provider,
            supports_tools=role_config.supports_tools,
            client=client,
        )

    if role_config.backend == "openai_compat":
        from lathe.llm.providers import detect_provider_from_role, get_api_key

        provider_name = detect_provider_from_role(role_config)
        api_key = get_api_key(provider_name) if provider_name else None
        return OpenAICompatClient(
            role_config=role_config,
            base_url=role_config.base_url,
            api_key=api_key,
            provider_name=provider_name,
            client=client if isinstance(client, httpx.AsyncClient) else None,
        )

    raise ValueError(f"Unsupported backend '{role_config.backend}'.")


get_client_for_config = get_client
