"""Session statistics and bottom status bar toolbar."""

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from prompt_toolkit.formatted_text import HTML

from lathe.config import LatheConfig
from lathe.llm.types import Usage

_STATUS_PRIORITY = ("warmup", "index")


@dataclass
class SessionStats:
    """Tracks token consumption, answer speed, and request count across a REPL session."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    request_count: int = 0
    status_message: str | None = None
    last_ttft_seconds: float | None = None
    last_tokens_per_second: float | None = None
    last_output_tokens: int | None = None
    last_duration_seconds: float | None = None
    last_model: str | None = None
    _status_tags: dict[str, str] = field(default_factory=dict, repr=False)

    def add_usage(self, usage: Usage | None) -> None:
        """Accumulate token counts from a completion or stream terminal chunk."""
        if usage:
            self.prompt_tokens += usage.prompt_tokens
            self.completion_tokens += usage.completion_tokens
            self.total_tokens += usage.total_tokens
        self.request_count += 1

    def begin_status(self, key: str, label: str) -> None:
        """Register an active background status tag and update status_message."""
        self._status_tags[key] = label
        self._refresh_status_message()

    def end_status(self, key: str) -> None:
        """Clear a background status tag and update status_message."""
        self._status_tags.pop(key, None)
        self._refresh_status_message()

    def _refresh_status_message(self) -> None:
        for priority_key in _STATUS_PRIORITY:
            if priority_key in self._status_tags:
                self.status_message = self._status_tags[priority_key]
                return
        if self._status_tags:
            self.status_message = next(iter(self._status_tags.values()))
        else:
            self.status_message = None

    def record_answer_speed(
        self,
        ttft_s: float | None,
        tokens_per_second: float | None,
        output_tokens: int | None = None,
        duration_s: float | None = None,
        model: str | None = None,
    ) -> None:
        """Store TTFT and throughput metrics for the most recent assistant answer."""
        self.last_ttft_seconds = ttft_s
        self.last_tokens_per_second = tokens_per_second
        self.last_output_tokens = output_tokens
        self.last_duration_seconds = duration_s
        self.last_model = model


def get_git_branch(cwd: Path | None = None) -> str:
    """Return the name of the current active git branch, or 'no-git'."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=cwd or Path.cwd(),
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if res.returncode == 0:
            branch = res.stdout.strip()
            return branch if branch else "detached"
    except Exception:
        pass
    return "no-git"


def get_repo_name(cwd: Path | None = None) -> str:
    """Return current repository or directory basename."""
    target = cwd or Path.cwd()
    return target.name or str(target)


def get_privacy_indicator(config: LatheConfig) -> tuple[str, str]:
    """Return (formatted_label, style_color) for the status bar privacy indicator."""
    if config.settings.privacy == "local-only":
        return "🔒 local", "ansigreen"

    from lathe.llm.providers import detect_provider_from_role

    mode = config.settings.mode
    if mode == "single":
        candidates = [config.roles.coder]
    elif mode == "dual":
        candidates = [config.roles.planner, config.roles.coder, config.get_reviewer()]
    else:
        candidates = [
            config.roles.coder,
            config.roles.planner,
            config.roles.router,
            config.get_reviewer(),
        ]

    providers: list[str] = []
    for role_cfg in candidates:
        prov = detect_provider_from_role(role_cfg)
        if prov and prov not in providers:
            providers.append(prov)

    if providers:
        return f"☁️ {providers[0]}", "ansicyan"
    return "🔒 local", "ansigreen"


def render_status_toolbar(config: LatheConfig, stats: SessionStats) -> HTML:
    """Format prompt_toolkit HTML bottom status bar."""
    repo = get_repo_name()
    branch = get_git_branch()
    mode = config.settings.mode
    privacy_label, privacy_color = get_privacy_indicator(config)

    # Short model names for compact status bar
    coder_name = config.roles.coder.model.split("/")[-1].split(":")[0]
    planner_name = config.roles.planner.model.split("/")[-1].split(":")[0]

    if mode == "dual":
        models_str = f"coder: {coder_name} | planner: {planner_name}"
    elif mode == "auto":
        router_name = config.roles.router.model.split("/")[-1].split(":")[0]
        models_str = f"router: {router_name} | coder: {coder_name}"
    else:
        models_str = f"coder: {coder_name}"

    tokens_str = f"{stats.total_tokens:,}"
    status_extra = (
        f" | <b>status:</b> <ansiyellow>{stats.status_message}</ansiyellow>"
        if stats.status_message
        else ""
    )

    return HTML(
        f"<style bg='#1e293b' fg='#f8fafc'> "
        f"<b>repo:</b> <ansicyan>{repo}</ansicyan> "
        f"| <b>git:</b> <ansigreen>{branch}</ansigreen> "
        f"| <b>mode:</b> <ansiyellow>{mode}</ansiyellow> "
        f"| <{privacy_color}>{privacy_label}</{privacy_color}> "
        f"| <b>models:</b> {models_str} "
        f"| <b>tokens:</b> <ansimagenta>{tokens_str}</ansimagenta>"
        f"{status_extra} "
        f"</style>"
    )
