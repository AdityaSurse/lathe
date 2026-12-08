"""Project and workspace safety guards."""

from __future__ import annotations

import os
from pathlib import Path


_NOT_A_PROJECT_MSG = "Not in a project folder — cd into a project for full features."


def _is_windows_system32(raw_path: str) -> bool:
    """Return True when raw_path points to Windows System32 (case/slash insensitive)."""
    normalized = raw_path.strip().replace("/", "\\").rstrip("\\").lower()
    if normalized == "c:\\windows\\system32":
        return True
    sysroot = os.environ.get("SystemRoot", "").strip().replace("/", "\\").rstrip("\\").lower()
    return bool(sysroot and normalized == f"{sysroot}\\system32")


def check_is_project_folder(folder: Path | str | None = None) -> tuple[bool, str | None]:
    """Check if the target directory is a valid project folder.

    Returns:
        (is_project, warning_message): False if folder is ~, /, C:\\Windows\\System32,
        or not a git repo with >2000 files.
    """
    raw_str = str(folder) if folder is not None else str(Path.cwd())
    if _is_windows_system32(raw_str):
        return False, _NOT_A_PROJECT_MSG

    target = Path(folder).resolve() if folder else Path.cwd().resolve()
    home = Path.home().resolve()
    root = Path("/").resolve()

    # 1. Home directory, root filesystem, or Windows System32 guard
    if target == home or target == root or _is_windows_system32(str(target)):
        return False, _NOT_A_PROJECT_MSG

    # 2. Check for git repository
    is_git_repo = (target / ".git").is_dir()
    if not is_git_repo:
        # Count files quickly, short-circuiting after 2,001 files
        file_count = 0
        try:
            for root_dir, dirs, files in os.walk(target):
                # Don't recurse into hidden or heavy directories
                dirs[:] = [
                    d
                    for d in dirs
                    if not d.startswith(".")
                    and d not in ("node_modules", ".venv", "venv", "__pycache__", "dist", "build")
                ]
                file_count += len(files)
                if file_count > 2000:
                    return False, _NOT_A_PROJECT_MSG
        except (PermissionError, OSError):
            return False, _NOT_A_PROJECT_MSG

    return True, None
