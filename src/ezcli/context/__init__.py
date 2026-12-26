"""Collect and represent local shell environment context."""

from __future__ import annotations

import os
import platform
import subprocess
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from ezcli.domain.models import EnvironmentContext

__all__ = [
    "EnvironmentContext",
    "collect_context",
    "format_shell_path",
    "get_current_directory",
    "get_current_shell",
    "get_environment_context",
    "get_operating_system",
]

_FALLBACK_OS = "unknown"
_FALLBACK_SHELL = ""


def get_current_directory() -> Path:
    """Return the current working directory with multi-tier fallback protection.

    Attempts to resolve Path.cwd(). If that fails due to deleted directories or
    permission constraints, falls back to the user's home directory, or root.
    """
    try:
        return Path.cwd()
    except (OSError, RuntimeError):
        try:
            return Path.home()
        except (OSError, RuntimeError):
            return Path(".")


def format_shell_path(directory: Path | str | None = None) -> str:
    """Format a directory path in zsh/fish shell style (e.g. ~/projects/EZcli).

    Replaces the user's home directory with '~' and normalizes directory separators
    to forward slashes as used in modern shell prompts.
    """
    if directory is None:
        target = get_current_directory()
    elif isinstance(directory, str):
        target = Path(directory)
    else:
        target = directory

    try:
        home = Path.home()
        target_resolved = target.resolve()
        home_resolved = home.resolve()
        if target_resolved == home_resolved:
            return "~"
        if target_resolved.is_relative_to(home_resolved):
            rel = target_resolved.relative_to(home_resolved).as_posix()
            return f"~/{rel}"
    except (ValueError, RuntimeError, OSError):
        pass

    return str(target).replace("\\", "/")


def get_current_shell() -> str:
    """Return the active shell identifier, or an empty string if unavailable."""
    try:
        shell = os.environ.get("SHELL", _FALLBACK_SHELL)
        return shell.strip() if shell else _FALLBACK_SHELL
    except Exception:
        return _FALLBACK_SHELL


def get_operating_system() -> str:
    """Return normalized operating system name with resilient fallback.

    Uses platform.system() as the primary source, falling back to os.name,
    and finally to a safe default placeholder without raising exceptions.
    """
    try:
        system_name = platform.system()
        if system_name:
            return system_name
        return os.name or _FALLBACK_OS
    except Exception:
        return _FALLBACK_OS


def _get_os_distribution(fallback: str) -> str:
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        return fallback
    return release.get("PRETTY_NAME") or release.get("NAME") or fallback


def _get_git_branch(directory: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
            cwd=directory,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=1,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (result.stdout.strip() or None) if result.returncode == 0 else None


def collect_context() -> dict[str, str]:
    """Collect basic environment information in the legacy dictionary format."""
    try:
        directory = str(get_current_directory())
    except Exception:
        directory = ""

    try:
        shell = get_current_shell()
    except Exception:
        shell = _FALLBACK_SHELL

    try:
        operating_system = get_operating_system()
    except Exception:
        operating_system = _FALLBACK_OS

    return {
        "current_directory": directory,
        "shell": shell,
        "operating_system": operating_system,
    }


def get_environment_context() -> EnvironmentContext:
    """Capture the terminal context before preparing a command."""
    captured_at = datetime.now().astimezone()
    basic = collect_context()
    directory = Path(basic["current_directory"])
    return EnvironmentContext(
        context_id=str(uuid4()),
        working_directory=str(directory) if directory.is_absolute() else "",
        current_shell=basic["shell"] or "/bin/bash",
        os_distribution=_get_os_distribution(basic["operating_system"]),
        git_branch=_get_git_branch(directory) if directory.is_absolute() else None,
        captured_at=captured_at,
    )
