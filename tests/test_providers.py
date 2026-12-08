"""Unit tests for cloud provider registry, keyring storage, model discovery, and error handling."""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from lathe.cli import app
from lathe.config import RoleConfig
from lathe.llm.base import LLMError
from lathe.llm.factory import get_client
from lathe.llm.hf import HFClient
from lathe.llm.openai_compat import OpenAICompatClient
from lathe.llm.providers import (
    PROVIDERS,
    build_chat_completions_url,
    build_models_url,
    fetch_provider_models,
    get_api_key,
    get_key_status,
    get_provider,
    mask_api_key,
    remove_api_key,
    reset_cloud_notices,
    set_api_key,
)
from lathe.llm.types import Message

runner = CliRunner()


def _install_fake_keyring(monkeypatch: pytest.MonkeyPatch) -> dict[tuple[str, str], str]:
    store: dict[tuple[str, str], str] = {}

    def _set_password(service: str, user: str, password: str) -> None:
        store[(service, user)] = password

    def _get_password(service: str, user: str) -> str | None:
        return store.get((service, user))

    def _delete_password(service: str, user: str) -> None:
        if (service, user) not in store:
            raise KeyError("not found")
        del store[(service, user)]

    fake_kr = SimpleNamespace(
        set_password=_set_password,
        get_password=_get_password,
        delete_password=_delete_password,
    )
    monkeypatch.setitem(sys.modules, "keyring", fake_kr)
    return store


def test_provider_registry_entries_and_urls() -> None:
    """Registry defines gemini, groq, openrouter, huggingface, custom with accurate URLs & envs."""
    assert set(PROVIDERS.keys()) == {"gemini", "groq", "openrouter", "huggingface", "custom"}

    assert get_provider("gemini").base_url == "https://generativelanguage.googleapis.com/v1beta/openai/"
    assert get_provider("gemini").env_var == "GEMINI_API_KEY"
    assert get_provider("groq").base_url == "https://api.groq.com/openai/v1"
    assert get_provider("groq").env_var == "GROQ_API_KEY"
    assert get_provider("openrouter").base_url == "https://openrouter.ai/api/v1"
    assert get_provider("openrouter").env_var == "OPENROUTER_API_KEY"
    assert get_provider("huggingface").backend == "hf"
    assert get_provider("huggingface").env_var == "HF_TOKEN"
    assert get_provider("custom").backend == "openai_compat"
    assert get_provider("custom").base_url is None

    assert (
        build_chat_completions_url("https://generativelanguage.googleapis.com/v1beta/openai/")
        == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    )
    assert (
        build_models_url("https://generativelanguage.googleapis.com/v1beta/openai/")
        == "https://generativelanguage.googleapis.com/v1beta/openai/models"
    )
    assert build_models_url("https://api.groq.com/openai/v1") == "https://api.groq.com/openai/v1/models"
    assert build_chat_completions_url("http://localhost:8000") == "http://localhost:8000/v1/chat/completions"


def test_keyring_storage_env_fallback_and_cli_keys_masking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keys store in keyring, fall back to env vars, and never print unmasked in CLI."""
    store = _install_fake_keyring(monkeypatch)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    secret = "gsk_super_secret_test_value_987654"
    res_set = runner.invoke(app, ["keys", "set", "groq"], input=f"{secret}\n")
    assert res_set.exit_code == 0
    assert "Saved key" in res_set.stdout
    assert secret not in res_set.stdout
    assert store[("lathe", "groq_api_key")] == secret
    assert get_api_key("groq") == secret

    res_list = runner.invoke(app, ["keys", "list"])
    assert res_list.exit_code == 0
    assert "groq" in res_list.stdout
    assert "keychain" in res_list.stdout
    assert mask_api_key(secret) in res_list.stdout
    assert secret not in res_list.stdout

    res_rm = runner.invoke(app, ["keys", "remove", "groq"])
    assert res_rm.exit_code == 0
    assert "Removed keychain API key" in res_rm.stdout
    assert get_api_key("groq") is None

    # Fallback to environment variable when keychain empty or unavailable
    monkeypatch.setenv("GEMINI_API_KEY", "AIza_env_secret_123456")
    is_set, masked, source = get_key_status("gemini")
    assert is_set is True
    assert masked == "AIza••••3456"
    assert source == "env (GEMINI_API_KEY)"
    assert get_api_key("gemini") == "AIza_env_secret_123456"

    # Keyring storage round-trip directly
    set_api_key("openrouter", "sk-or-v1-test-12345678")
    assert get_api_key("openrouter") == "sk-or-v1-test-12345678"
    assert remove_api_key("openrouter") is True
    assert remove_api_key("openrouter") is False


def test_fetch_provider_models_mocked_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """fetch_provider_models parses /models for OpenAI-style and Gemini responses."""
    seen_urls: list[str] = []
    seen_auth: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        seen_auth.append(request.headers.get("Authorization", ""))
        if "groq.com" in str(request.url):
            return httpx.Response(
                200,
                json={"data": [{"id": "llama-3.3-70b-versatile"}, {"id": "qwen-2.5-coder-32b"}]},
            )
        return httpx.Response(
            200,
            json={"models": [{"name": "models/gemini-2.5-flash"}, {"name": "models/gemini-2.5-pro"}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    groq_models = fetch_provider_models("groq", api_key="gsk_test", client=client)
    assert groq_models == ["llama-3.3-70b-versatile", "qwen-2.5-coder-32b"]
    assert seen_urls[-1] == "https://api.groq.com/openai/v1/models"
    assert seen_auth[-1] == "Bearer gsk_test"

    gemini_models = fetch_provider_models("gemini", api_key="AIza_test", client=client)
    assert gemini_models == ["gemini-2.5-flash", "gemini-2.5-pro"]
    assert seen_urls[-1] == "https://generativelanguage.googleapis.com/v1beta/openai/models"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "body", "expected_snippet"),
    [
        (
            401,
            {"error": {"message": "Invalid API key provided", "code": "invalid_api_key"}},
            "Invalid or rejected API key for Groq",
        ),
        (
            402,
            {"error": {"message": "Insufficient quota remaining", "code": "insufficient_quota"}},
            "Quota exceeded for Groq",
        ),
        (
            429,
            {"error": {"message": "Rate limit reached for requests"}},
            "Rate limit reached for Groq",
        ),
    ],
)
async def test_cloud_provider_clear_http_errors_never_leak_key(
    status_code: int,
    body: dict[str, Any],
    expected_snippet: str,
) -> None:
    """Invalid key, quota exceeded, and rate limits raise actionable errors without exposing keys."""
    secret = "gsk_never_leak_this_key_999"

    def handler(_request: httpx.Request) -> httpx.Response:
        headers = {"retry-after": "12"} if status_code == 429 else {}
        return httpx.Response(status_code, json=body, headers=headers)

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    role_cfg = RoleConfig(
        backend="openai_compat",
        model="qwen-2.5-coder-32b",
        base_url="https://api.groq.com/openai/v1",
        provider="groq",
    )
    client = OpenAICompatClient(
        role_config=role_cfg,
        api_key=secret,
        provider_name="groq",
        client=async_client,
        max_retries=0,
    )

    with pytest.raises(LLMError) as exc_info:
        async for _ in client.chat([Message(role="user", content="hello")]):
            pass

    err_msg = str(exc_info.value)
    assert expected_snippet in err_msg
    assert secret not in err_msg


@pytest.mark.asyncio
async def test_cloud_notice_emitted_once_per_session_and_skipped_for_local(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """First cloud call prints 'Using <provider> — your code is sent to their servers.' once."""
    reset_cloud_notices()
    _install_fake_keyring(monkeypatch)
    set_api_key("openrouter", "sk-or-test-key-1234")

    def handler(_request: httpx.Request) -> httpx.Response:
        lines = [
            "data: " + json.dumps({"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]}) + "\n\n",
            "data: [DONE]\n\n",
        ]
        return httpx.Response(200, content="".join(lines).encode("utf-8"))

    async_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    cloud_cfg = RoleConfig(
        backend="openai_compat",
        model="qwen/qwen3-coder:free",
        base_url="https://openrouter.ai/api/v1",
        provider="openrouter",
    )
    client = get_client(cloud_cfg, client=async_client)
    assert isinstance(client, OpenAICompatClient)
    assert client.api_key == "sk-or-test-key-1234"

    # First call emits notice
    _ = [c async for c in client.chat([Message(role="user", content="hi")])]
    first_out = capsys.readouterr().out
    assert "Using openrouter — your code is sent to their servers." in first_out

    # Second call in same session does NOT repeat notice
    _ = [c async for c in client.chat([Message(role="user", content="hi again")])]
    second_out = capsys.readouterr().out
    assert "your code is sent to their servers" not in second_out

    # Local openai_compat endpoint never emits cloud notice
    local_cfg = RoleConfig(
        backend="openai_compat",
        model="local-vllm",
        base_url="http://localhost:8000/v1",
    )
    local_client = get_client(local_cfg, client=async_client)
    _ = [c async for c in local_client.chat([Message(role="user", content="hi")])]
    local_out = capsys.readouterr().out
    assert "your code is sent to their servers" not in local_out

    # Hugging Face backend emits notice once
    class FakeHFStream:
        def __aiter__(self) -> Any:
            async def _gen() -> Any:
                yield SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            delta=SimpleNamespace(content="hf-ok", tool_calls=None),
                            finish_reason="stop",
                        )
                    ],
                    usage=None,
                )

            return _gen()

    class FakeHFClient:
        async def chat_completion(self, **_kw: Any) -> Any:
            return FakeHFStream()

    hf_client = HFClient(
        role_config=RoleConfig(backend="hf", model="Qwen/Qwen2.5-Coder-7B"),
        token="hf_test_123",
        client=FakeHFClient(),
    )
    _ = [c async for c in hf_client.chat([Message(role="user", content="hi")])]
    hf_out = capsys.readouterr().out
    assert "Using huggingface — your code is sent to their servers." in hf_out
