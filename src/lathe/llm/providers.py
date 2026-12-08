"""Cloud provider registry, OS keychain secret storage, model discovery, and error formatting."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urlsplit

import httpx
from rich.console import Console

from lathe.llm.base import LLMError

if TYPE_CHECKING:
    from lathe.config import RoleConfig

KEYRING_SERVICE = "lathe"

_NOTIFIED_CLOUD_PROVIDERS: set[str] = set()
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1"}


@dataclass(frozen=True)
class ProviderInfo:
    """Metadata describing a supported cloud or OpenAI-compatible inference provider."""

    name: str
    display_name: str
    backend: Literal["openai_compat", "hf"]
    base_url: str | None
    env_var: str
    key_url: str
    notes: str = ""


PROVIDERS: dict[str, ProviderInfo] = {
    "gemini": ProviderInfo(
        name="gemini",
        display_name="Google Gemini",
        backend="openai_compat",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        env_var="GEMINI_API_KEY",
        key_url="https://aistudio.google.com/apikey",
        notes="Free tier via Google AI Studio (OpenAI-compatible endpoint).",
    ),
    "groq": ProviderInfo(
        name="groq",
        display_name="Groq",
        backend="openai_compat",
        base_url="https://api.groq.com/openai/v1",
        env_var="GROQ_API_KEY",
        key_url="https://console.groq.com/keys",
        notes="Fast LPU inference with generous free rate limits.",
    ),
    "openrouter": ProviderInfo(
        name="openrouter",
        display_name="OpenRouter",
        backend="openai_compat",
        base_url="https://openrouter.ai/api/v1",
        env_var="OPENROUTER_API_KEY",
        key_url="https://openrouter.ai/keys",
        notes="Unified gateway to free and paid models (e.g. :free variants).",
    ),
    "huggingface": ProviderInfo(
        name="huggingface",
        display_name="Hugging Face",
        backend="hf",
        base_url="https://router.huggingface.co/v1",
        env_var="HF_TOKEN",
        key_url="https://huggingface.co/settings/tokens",
        notes="Hugging Face Inference Providers API.",
    ),
    "custom": ProviderInfo(
        name="custom",
        display_name="Custom OpenAI-Compatible",
        backend="openai_compat",
        base_url=None,
        env_var="OPENAI_API_KEY",
        key_url="",
        notes="Any OpenAI-compatible base URL and API key.",
    ),
}


def get_provider(name: str) -> ProviderInfo:
    """Lookup provider metadata by name (case-insensitive) or raise ValueError."""
    key = name.strip().lower()
    if key in PROVIDERS:
        return PROVIDERS[key]
    valid = ", ".join(PROVIDERS.keys())
    raise ValueError(f"Unknown provider '{name}'. Valid providers: {valid}")


def list_providers() -> list[ProviderInfo]:
    """Return all registered providers in display order."""
    return list(PROVIDERS.values())


def _keyring_account(provider_name: str) -> str:
    return f"{provider_name.strip().lower()}_api_key"


def _load_keyring_module() -> Any | None:
    try:
        import keyring

        return keyring
    except ImportError:
        return None


def set_api_key(provider: str, api_key: str) -> str:
    """Save an API key in the OS keychain via keyring. Returns storage backend description."""
    spec = get_provider(provider)
    cleaned = api_key.strip()
    if not cleaned:
        raise ValueError("API key cannot be empty.")

    kr = _load_keyring_module()
    if kr is None:
        raise RuntimeError(
            f"The 'keyring' library is not available. Set {spec.env_var} in your environment instead."
        )

    try:
        kr.set_password(KEYRING_SERVICE, _keyring_account(spec.name), cleaned)
    except Exception as exc:
        raise RuntimeError(
            f"Could not store key in OS keychain ({exc}). "
            f"Set {spec.env_var} in your environment instead."
        ) from exc
    return "keychain"


def get_api_key(provider: str, fallback_env: bool = True) -> str | None:
    """Retrieve API key from OS keychain first, falling back to environment variables."""
    spec = get_provider(provider)
    kr = _load_keyring_module()
    if kr is not None:
        try:
            secret = kr.get_password(KEYRING_SERVICE, _keyring_account(spec.name))
            if secret and str(secret).strip():
                return str(secret).strip()
        except Exception:
            pass

    if not fallback_env:
        return None

    env_val = os.environ.get(spec.env_var)
    if env_val and env_val.strip():
        return env_val.strip()

    if spec.name == "huggingface":
        alt = os.environ.get("HUGGING_FACE_HUB_TOKEN")
        if alt and alt.strip():
            return alt.strip()
    elif spec.name == "custom":
        alt = os.environ.get("CUSTOM_API_KEY")
        if alt and alt.strip():
            return alt.strip()

    return None


def remove_api_key(provider: str) -> bool:
    """Delete stored API key for provider from the OS keychain. Returns True if removed."""
    spec = get_provider(provider)
    kr = _load_keyring_module()
    if kr is None:
        return False

    try:
        existing = kr.get_password(KEYRING_SERVICE, _keyring_account(spec.name))
        if existing is None:
            return False
        kr.delete_password(KEYRING_SERVICE, _keyring_account(spec.name))
        return True
    except Exception:
        return False


def mask_api_key(api_key: str | None) -> str:
    """Return a masked preview of an API key so the full secret is never displayed."""
    if not api_key:
        return "-"
    stripped = api_key.strip()
    if len(stripped) <= 8:
        return "••••"
    return f"{stripped[:4]}••••{stripped[-4:]}"


def get_key_status(provider: str) -> tuple[bool, str, str]:
    """Return (is_set, masked_preview, source_label) for a provider without revealing secrets."""
    spec = get_provider(provider)
    kr = _load_keyring_module()
    if kr is not None:
        try:
            secret = kr.get_password(KEYRING_SERVICE, _keyring_account(spec.name))
            if secret and str(secret).strip():
                return True, mask_api_key(str(secret)), "keychain"
        except Exception:
            pass

    env_val = os.environ.get(spec.env_var)
    if env_val and env_val.strip():
        return True, mask_api_key(env_val), f"env ({spec.env_var})"

    if spec.name == "huggingface":
        alt = os.environ.get("HUGGING_FACE_HUB_TOKEN")
        if alt and alt.strip():
            return True, mask_api_key(alt), "env (HUGGING_FACE_HUB_TOKEN)"
    elif spec.name == "custom":
        alt = os.environ.get("CUSTOM_API_KEY")
        if alt and alt.strip():
            return True, mask_api_key(alt), "env (CUSTOM_API_KEY)"

    return False, "-", "not set"


def build_chat_completions_url(base_url: str) -> str:
    """Construct OpenAI-compatible /chat/completions endpoint without breaking path prefixes."""
    trimmed = base_url.strip().rstrip("/")
    parsed = urlsplit(trimmed)
    if not parsed.path.rstrip("/"):
        return f"{trimmed}/v1/chat/completions"
    return f"{trimmed}/chat/completions"


def build_models_url(base_url: str) -> str:
    """Construct OpenAI-compatible /models discovery URL."""
    trimmed = base_url.strip().rstrip("/")
    parsed = urlsplit(trimmed)
    if not parsed.path.rstrip("/"):
        return f"{trimmed}/v1/models"
    return f"{trimmed}/models"


def detect_provider_from_role(role_config: RoleConfig) -> str | None:
    """Identify the cloud provider name for a RoleConfig, or None for local servers."""
    if role_config.backend == "hf":
        if role_config.provider and role_config.provider not in ("", "auto"):
            return role_config.provider
        return "huggingface"

    if role_config.backend != "openai_compat":
        return None

    if role_config.provider and role_config.provider not in ("", "auto"):
        return role_config.provider

    base = (role_config.base_url or "").strip().lower()
    if not base:
        return None

    if "generativelanguage.googleapis.com" in base:
        return "gemini"
    if "api.groq.com" in base:
        return "groq"
    if "openrouter.ai" in base:
        return "openrouter"
    if "huggingface.co" in base:
        return "huggingface"

    host = (urlsplit(base).hostname or "").lower()
    if host and host not in _LOCAL_HOSTS:
        return "custom"
    return None


def reset_cloud_notices() -> None:
    """Clear per-session cloud usage notice tracking (intended for unit tests)."""
    _NOTIFIED_CLOUD_PROVIDERS.clear()


def notify_cloud_provider_once(provider: str | None, console: Console | None = None) -> bool:
    """Print the one-line cloud data notice the first time a cloud provider is used."""
    if not provider:
        return False
    key = provider.strip().lower()
    if not key or key in _NOTIFIED_CLOUD_PROVIDERS:
        return False
    _NOTIFIED_CLOUD_PROVIDERS.add(key)
    out = console or Console()
    out.print(f"[dim]Using {key} — your code is sent to their servers.[/dim]")
    return True


def classify_provider_http_error(
    status_code: int,
    body_text: str = "",
    provider: str | None = None,
    retry_after: str | None = None,
) -> LLMError:
    """Produce actionable error messages for invalid API keys, quota exceeded, and rate limits."""
    low = (body_text or "").lower()
    prov_key = (provider or "").strip().lower()
    spec = PROVIDERS.get(prov_key)
    label = spec.display_name if spec else (provider or "provider")
    key_hint = f"`lathe keys set {spec.name}`" if spec else "`lathe keys set <provider>`"
    url_hint = f" or check {spec.key_url}" if spec and spec.key_url else ""

    # 1. Quota / billing exhausted (check before generic 429 rate-limit)
    quota_keywords = (
        "insufficient_quota",
        "exceeded your current quota",
        "quota exceeded",
        "resource_exhausted",
        "billing",
        "credit",
        "payment required",
    )
    if status_code == 402 or any(kw in low for kw in quota_keywords):
        return LLMError(
            f"Quota exceeded for {label} (HTTP {status_code}). "
            f"Check your plan/usage{url_hint}, or switch models/providers with `lathe setup`."
        )

    # 2. Invalid / unauthorized API key
    auth_keywords = (
        "invalid_api_key",
        "invalid api key",
        "api key not valid",
        "api_key_invalid",
        "incorrect api key",
        "unauthorized",
        "invalid token",
        "authentication",
    )
    if status_code in (401, 403) or any(kw in low for kw in auth_keywords):
        return LLMError(
            f"Invalid or rejected API key for {label} (HTTP {status_code}). "
            f"Run {key_hint} to update your key{url_hint}."
        )

    # 3. Rate limit exceeded
    if status_code == 429 or "rate limit" in low or "rate_limit" in low or "too many requests" in low:
        wait_note = f" (retry after {retry_after}s)" if retry_after else ""
        return LLMError(
            f"Rate limit reached for {label} (HTTP 429){wait_note}. "
            "Wait a moment and retry, or pick another model/provider with `lathe setup`."
        )

    detail = body_text.strip()[:300] if body_text else "No details returned."
    return LLMError(f"{label} returned HTTP {status_code}: {detail}")


def _extract_model_ids(payload: Any) -> list[str]:
    """Extract unique model identifiers from /models JSON payloads."""
    items: list[Any] = []
    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            items = payload["data"]
        elif isinstance(payload.get("models"), list):
            items = payload["models"]
    elif isinstance(payload, list):
        items = payload

    seen: set[str] = set()
    models: list[str] = []
    for entry in items:
        model_id = ""
        if isinstance(entry, str):
            model_id = entry.strip()
        elif isinstance(entry, dict):
            raw_id = entry.get("id") or entry.get("name") or ""
            model_id = str(raw_id).strip()
            if model_id.startswith("models/"):
                model_id = model_id[len("models/") :]
        if model_id and model_id not in seen:
            seen.add(model_id)
            models.append(model_id)
    return models


def fetch_provider_models(
    provider: str,
    api_key: str | None = None,
    base_url: str | None = None,
    client: httpx.Client | None = None,
    timeout: float = 10.0,
) -> list[str]:
    """Fetch available model IDs from a provider's OpenAI-compatible /models endpoint."""
    spec = get_provider(provider)
    effective_base = (base_url or spec.base_url or "").strip().rstrip("/")
    if not effective_base:
        raise ValueError(f"A base URL is required to fetch models for '{spec.name}'.")

    effective_key = api_key if api_key is not None else get_api_key(spec.name)
    url = build_models_url(effective_base)
    headers: dict[str, str] = {"Accept": "application/json"}
    if effective_key:
        headers["Authorization"] = f"Bearer {effective_key}"

    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout)
    try:
        try:
            resp = http_client.get(url, headers=headers)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise LLMError(
                f"Could not connect to {spec.display_name} at {url}: {exc}"
            ) from exc

        if resp.status_code >= 400:
            raise classify_provider_http_error(
                resp.status_code,
                resp.text,
                provider=spec.name,
                retry_after=resp.headers.get("retry-after"),
            )

        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            raise LLMError(
                f"Invalid JSON returned from {spec.display_name} /models endpoint."
            ) from exc

        return _extract_model_ids(data)
    finally:
        if owns_client:
            http_client.close()
