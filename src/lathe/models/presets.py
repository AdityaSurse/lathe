"""Model presets for local Ollama runtimes (Qwen, Gemma, Mixed).

Provides preconfigured roles (planner, coder, reviewer, router) tuned for
accuracy, speed, and RAM efficiency.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lathe.config import RoleConfig
from lathe.llm.types import Message


@dataclass(frozen=True)
class ModelPreset:
    """Preconfigured multi-model team for planner, coder, reviewer, and router roles."""

    name: str
    display_name: str
    description: str
    planner: RoleConfig
    coder: RoleConfig
    reviewer: RoleConfig
    router: RoleConfig
    mode: str = "auto"

    def get_unique_models(self) -> list[str]:
        """Return list of distinct model identifiers needed by this preset."""
        seen: list[str] = []
        for r in (self.planner, self.coder, self.reviewer, self.router):
            if r.model not in seen:
                seen.append(r.model)
        return seen

    def to_toml_dict(self) -> dict[str, Any]:
        """Convert preset roles into dictionary structure for lathe.toml."""
        return {
            "roles": {
                "planner": self.planner.model_dump(exclude_none=True),
                "coder": self.coder.model_dump(exclude_none=True),
                "reviewer": self.reviewer.model_dump(exclude_none=True),
                "router": self.router.model_dump(exclude_none=True),
            }
        }


# Qwen Preset (Default): DeepSeek-R1 planner + Qwen2.5-Coder 7B coder + Qwen2.5-Coder 1.5B router
PRESET_QWEN = ModelPreset(
    name="qwen",
    display_name="Qwen Team (Default)",
    description=(
        "DeepSeek-R1 Distill 7B reasoning planner, Qwen2.5-Coder 7B execution coder, "
        "and lightweight Qwen 1.5B router."
    ),
    planner=RoleConfig(
        backend="ollama",
        model="hf.co/bartowski/DeepSeek-R1-Distill-Qwen-7B-GGUF:Q4_K_M",
        temperature=0.6,
        max_tokens=1536,
        context_window=32768,
    ),
    coder=RoleConfig(
        backend="ollama",
        model="hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M",
        temperature=0.2,
        max_tokens=2048,
        context_window=32768,
    ),
    reviewer=RoleConfig(
        backend="ollama",
        model="hf.co/bartowski/DeepSeek-R1-Distill-Qwen-7B-GGUF:Q4_K_M",
        temperature=0.2,
        max_tokens=1536,
        context_window=32768,
    ),
    router=RoleConfig(
        backend="ollama",
        model="hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M",
        temperature=0.0,
        max_tokens=512,
        context_window=8192,
    ),
)

# Gemma Preset: Google Gemma family across all roles
PRESET_GEMMA = ModelPreset(
    name="gemma",
    display_name="Google Gemma Team",
    description=(
        "Pure Google Gemma setup: gemma4:e4b for planning, coding, and code review, "
        "paired with ultra-fast gemma4:e2b for task routing."
    ),
    planner=RoleConfig(
        backend="ollama",
        model="gemma4:e4b",
        temperature=0.6,
        max_tokens=1536,
        context_window=32768,
    ),
    coder=RoleConfig(
        backend="ollama",
        model="gemma4:e4b",
        temperature=0.2,
        max_tokens=2048,
        context_window=32768,
    ),
    reviewer=RoleConfig(
        backend="ollama",
        model="gemma4:e4b",
        temperature=0.2,
        max_tokens=1536,
        context_window=32768,
    ),
    router=RoleConfig(
        backend="ollama",
        model="gemma4:e2b",
        temperature=0.0,
        max_tokens=512,
        context_window=32768,
    ),
)

# Mixed Preset: Qwen 7B coder + DeepSeek-R1 planner + Gemma 2B router
PRESET_MIXED = ModelPreset(
    name="mixed",
    display_name="Mixed Hybrid Team",
    description=(
        "Best-of-both hybrid: Qwen2.5-Coder 7B coder, DeepSeek-R1 Distill 7B reasoning planner, "
        "and Google Gemma 2B fast router."
    ),
    planner=RoleConfig(
        backend="ollama",
        model="hf.co/bartowski/DeepSeek-R1-Distill-Qwen-7B-GGUF:Q4_K_M",
        temperature=0.6,
        max_tokens=1536,
        context_window=32768,
    ),
    coder=RoleConfig(
        backend="ollama",
        model="hf.co/bartowski/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M",
        temperature=0.2,
        max_tokens=2048,
        context_window=32768,
    ),
    reviewer=RoleConfig(
        backend="ollama",
        model="hf.co/bartowski/DeepSeek-R1-Distill-Qwen-7B-GGUF:Q4_K_M",
        temperature=0.2,
        max_tokens=1536,
        context_window=32768,
    ),
    router=RoleConfig(
        backend="ollama",
        model="gemma4:e2b",
        temperature=0.0,
        max_tokens=512,
        context_window=32768,
    ),
)

# Lite Preset: 8 GB RAM / no-GPU laptops (single mode)
PRESET_LITE = ModelPreset(
    name="lite",
    display_name="Lite (8 GB RAM / CPU)",
    description=(
        "Lightweight preset for 8 GB RAM / no-GPU laptops: Qwen 1.5B coder & router "
        "with Gemma 4 e2b planner & reviewer in single mode."
    ),
    mode="single",
    planner=RoleConfig(
        backend="ollama",
        model="gemma4:e2b",
        temperature=0.6,
        max_tokens=1536,
        context_window=8192,
    ),
    coder=RoleConfig(
        backend="ollama",
        model="hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M",
        temperature=0.2,
        max_tokens=2048,
        context_window=8192,
    ),
    reviewer=RoleConfig(
        backend="ollama",
        model="gemma4:e2b",
        temperature=0.2,
        max_tokens=1536,
        context_window=8192,
    ),
    router=RoleConfig(
        backend="ollama",
        model="hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M",
        temperature=0.0,
        max_tokens=512,
        context_window=8192,
    ),
)

# Hybrid Preset: Local coder & router for chat/simple, planner ready for cloud or local fallback
PRESET_HYBRID = ModelPreset(
    name="hybrid",
    display_name="Hybrid (Local + Cloud Planner)",
    description=(
        "Hybrid team: fast local Qwen 1.5B for chat and simple tasks, paired with a cloud planner "
        "(or local gemma4:e2b fallback) reserved for complex tasks."
    ),
    mode="auto",
    planner=RoleConfig(
        backend="ollama",
        model="gemma4:e2b",
        temperature=0.6,
        max_tokens=1536,
        context_window=8192,
    ),
    coder=RoleConfig(
        backend="ollama",
        model="hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M",
        temperature=0.2,
        max_tokens=2048,
        context_window=8192,
    ),
    reviewer=RoleConfig(
        backend="ollama",
        model="gemma4:e2b",
        temperature=0.2,
        max_tokens=1536,
        context_window=8192,
    ),
    router=RoleConfig(
        backend="ollama",
        model="hf.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF:Q4_K_M",
        temperature=0.0,
        max_tokens=512,
        context_window=8192,
    ),
)

PRESETS: dict[str, ModelPreset] = {
    "qwen": PRESET_QWEN,
    "gemma": PRESET_GEMMA,
    "mixed": PRESET_MIXED,
    "lite": PRESET_LITE,
    "hybrid": PRESET_HYBRID,
}


def get_preset(name: str) -> ModelPreset:
    """Retrieve preset by name (case-insensitive) or raise ValueError."""
    key = name.strip().lower()
    if key in PRESETS:
        return PRESETS[key]
    valid = ", ".join(PRESETS.keys())
    raise ValueError(f"Unknown model preset '{name}'. Available presets: {valid}")


def list_presets() -> list[ModelPreset]:
    """Return all available model presets."""
    return list(PRESETS.values())


def strip_thinking_blocks(text: str) -> str:
    """Remove <think>...</think> and <thought>...</thought> reasoning blocks from model output.

    Handles DeepSeek-R1 and Gemma thinking-mode generations to isolate pure JSON or code.
    """
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE)
    cleaned = re.sub(r"<thought>[\s\S]*?</thought>", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def format_messages_with_system_fallback(
    messages: list[Message],
    support_system: bool = True,
) -> list[dict[str, Any]]:
    """Format messages for Ollama API, prepending system prompt if system role is unsupported.

    If support_system is False (e.g. for model templates lacking system role tags),
    system prompt contents are concatenated and prefixed to the first user message.
    """
    if support_system:
        formatted: list[dict[str, Any]] = []
        for msg in messages:
            entry: dict[str, Any] = {"role": msg.role, "content": msg.content}
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "function": {
                            "name": tc.name,
                            "arguments": tc.arguments,
                        }
                    }
                    for tc in msg.tool_calls
                ]
            formatted.append(entry)
        return formatted

    # Fallback: extract all system messages
    system_parts: list[str] = [m.content for m in messages if m.role == "system" and m.content]
    system_text = "\n\n".join(system_parts).strip()

    formatted_fallback: list[dict[str, Any]] = []
    first_user_handled = False

    for msg in messages:
        if msg.role == "system":
            continue

        entry = {"role": msg.role, "content": msg.content}
        if msg.tool_calls:
            entry["tool_calls"] = [
                {
                    "function": {
                        "name": tc.name,
                        "arguments": tc.arguments,
                    }
                }
                for tc in msg.tool_calls
            ]

        if msg.role == "user" and not first_user_handled:
            if system_text:
                entry["content"] = f"{system_text}\n\n{msg.content}"
            first_user_handled = True

        formatted_fallback.append(entry)

    # If there was a system prompt but NO user message in history
    if not first_user_handled and system_text:
        formatted_fallback.insert(0, {"role": "user", "content": system_text})

    return formatted_fallback


def _format_role_toml(section_name: str, role: RoleConfig) -> str:
    """Serialize a RoleConfig block including optional provider and base_url."""
    lines = [
        f"[{section_name}]",
        f'backend = "{role.backend}"',
        f'model = "{role.model}"',
        f"temperature = {role.temperature}",
        f"max_tokens = {role.max_tokens}",
        f"context_window = {role.context_window}",
    ]
    if role.provider and role.provider != "auto":
        lines.append(f'provider = "{role.provider}"')
    if role.base_url:
        lines.append(f'base_url = "{role.base_url}"')
    return "\n".join(lines)


def _preset_privacy(preset: ModelPreset) -> str:
    from lathe.llm.providers import detect_provider_from_role

    for r in (preset.planner, preset.coder, preset.reviewer, preset.router):
        if detect_provider_from_role(r) is not None:
            return "allow-cloud"
    return "local-only"


def generate_preset_toml(preset: ModelPreset) -> str:
    """Generate complete lathe.toml configuration text using the specified preset."""
    privacy_val = _preset_privacy(preset)
    roles_block = "\n\n".join(
        [
            _format_role_toml("roles.planner", preset.planner),
            _format_role_toml("roles.coder", preset.coder),
            _format_role_toml("roles.reviewer", preset.reviewer),
            _format_role_toml("roles.router", preset.router),
        ]
    )
    return f"""# Lathe Configuration File
# Initialized with preset: {preset.name} ({preset.display_name})
# Project-level config (overrides ~/.config/lathe/lathe.toml)
# Note: Secrets (HF_TOKEN, API keys) must NEVER be placed in this file; use `lathe keys` or env vars.

[settings]
mode = "{preset.mode}"          # "auto" (task router) | "single" (coder) | "dual" (planner + coder)
privacy = "{privacy_val}"       # "local-only" | "allow-cloud"
max_agent_steps = 25           # Maximum execution steps per task
auto_approve_reads = true      # Automatically permit non-mutating file inspection
theme = "lathe-dark"           # Rich terminal color theme
blocked_commands = [
    "rm -rf /",
    "rm -rf ~",
    "git reset --hard",
    "mkfs",
    "dd if="
]

{roles_block}
"""


def apply_preset_to_toml_file(preset: ModelPreset, target_path: Path) -> None:
    """Write preset roles into target lathe.toml, creating it or updating roles section."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    if not target_path.exists():
        target_path.write_text(generate_preset_toml(preset), encoding="utf-8")
        return

    privacy_val = _preset_privacy(preset)
    content = target_path.read_text(encoding="utf-8")
    # Update or insert [settings] mode and privacy
    if "[settings]" in content:
        if re.search(r'(?m)^mode\s*=\s*"[^"]*"', content):
            content = re.sub(
                r'(?m)^mode\s*=\s*"[^"]*"',
                f'mode = "{preset.mode}"',
                content,
                count=1,
            )
        else:
            content = content.replace("[settings]", f'[settings]\nmode = "{preset.mode}"', 1)

        if re.search(r'(?m)^privacy\s*=\s*"[^"]*"', content):
            content = re.sub(
                r'(?m)^privacy\s*=\s*"[^"]*"',
                f'privacy = "{privacy_val}"',
                content,
                count=1,
            )
        else:
            content = content.replace("[settings]", f'[settings]\nprivacy = "{privacy_val}"', 1)
    else:
        content = f'[settings]\nmode = "{preset.mode}"\nprivacy = "{privacy_val}"\n\n{content}'

    # If [roles] sections exist, replace the roles block cleanly
    roles_block = (
        "\n\n".join(
            [
                _format_role_toml("roles.planner", preset.planner),
                _format_role_toml("roles.coder", preset.coder),
                _format_role_toml("roles.reviewer", preset.reviewer),
                _format_role_toml("roles.router", preset.router),
            ]
        )
        + "\n"
    )
    if "[roles" in content:
        # Replace everything from the first [roles. to the next top-level table or EOF
        cleaned = re.sub(
            r"\[roles\.[a-z]+\][\s\S]*?(?=\n\[(?!roles)[a-zA-Z0-9_\-]+\]|\Z)",
            "",
            content,
        ).rstrip()
        new_content = f"{cleaned}\n\n{roles_block}"
    else:
        new_content = f"{content.rstrip()}\n\n{roles_block}"

    target_path.write_text(new_content, encoding="utf-8")
