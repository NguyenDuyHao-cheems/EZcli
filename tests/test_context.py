"""Tests for environment context collection."""

import subprocess
from pathlib import Path
from uuid import UUID

import pytest

from ezcli.context import (
    collect_context,
    format_shell_path,
    get_current_directory,
    get_current_shell,
    get_environment_context,
    get_operating_system,
)


def test_get_current_directory() -> None:
    assert get_current_directory() == Path.cwd()


def test_get_current_directory_fallback_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _failing_cwd() -> Path:
        raise OSError("Permission denied")

    monkeypatch.setattr(Path, "cwd", _failing_cwd)
    assert get_current_directory() == Path.home()


def test_get_current_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SHELL", "/bin/bash")

    assert get_current_shell() == "/bin/bash"


def test_get_current_shell_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SHELL", raising=False)

    assert get_current_shell() == ""


def test_get_operating_system() -> None:
    os_name = get_operating_system()
    assert isinstance(os_name, str)
    assert len(os_name) > 0


def test_get_operating_system_fallback_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _failing_system() -> str:
        raise RuntimeError("system call failed")

    monkeypatch.setattr("platform.system", _failing_system)
    monkeypatch.setattr("os.name", "")
    assert get_operating_system() == "unknown"


def test_collect_context_contains_expected_keys() -> None:
    context = collect_context()

    assert set(context) == {
        "current_directory",
        "shell",
        "operating_system",
    }
    assert context["current_directory"] == str(Path.cwd())
    assert isinstance(context["operating_system"], str)


def test_collect_context_does_not_crash_when_helpers_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail() -> str:
        raise RuntimeError("boom")

    monkeypatch.setattr("ezcli.context.get_current_directory", _fail)
    monkeypatch.setattr("ezcli.context.get_current_shell", _fail)
    monkeypatch.setattr("ezcli.context.get_operating_system", _fail)

    context = collect_context()
    assert isinstance(context, dict)
    assert "current_directory" in context
    assert "shell" in context
    assert "operating_system" in context


def test_get_current_directory_fallback_to_root_on_home_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail() -> Path:
        raise OSError("failed")

    monkeypatch.setattr(Path, "cwd", _fail)
    monkeypatch.setattr(Path, "home", _fail)
    assert get_current_directory() == Path(".")


def test_environment_context_immutability_and_dict() -> None:
    from dataclasses import FrozenInstanceError

    from ezcli.context import EnvironmentContext
    from ezcli.domain.models import EnvironmentContext as DomainContext

    ctx = get_environment_context()
    assert isinstance(ctx, EnvironmentContext)
    assert EnvironmentContext is DomainContext
    assert UUID(ctx.context_id).version == 4
    assert ctx.context_id != get_environment_context().context_id
    assert ctx.captured_at.utcoffset() is not None
    with pytest.raises(FrozenInstanceError):
        ctx.working_directory = "/"  # type: ignore[misc]

    assert ctx.to_dict() == {
        "context_id": ctx.context_id,
        "working_directory": str(Path.cwd()),
        "current_shell": ctx.current_shell,
        "os_distribution": ctx.os_distribution,
        "git_branch": ctx.git_branch,
        "captured_at": ctx.captured_at.isoformat(),
    }


def test_environment_context_captures_distribution_and_branch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "platform.freedesktop_os_release", lambda: {"PRETTY_NAME": "Test Linux"}
    )

    def git(
        command: list[str], *, cwd: Path, timeout: float, **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        assert command == ["git", "symbolic-ref", "--quiet", "--short", "HEAD"]
        assert cwd == tmp_path
        assert 0 < timeout <= 1
        return subprocess.CompletedProcess(command, 0, "test-branch\n", "")

    monkeypatch.setattr("ezcli.context.subprocess.run", git)
    ctx = get_environment_context()
    assert ctx.os_distribution == "Test Linux"
    assert ctx.git_branch == "test-branch"
    assert ctx.prompt_context()["git_branch"] == "test-branch"


@pytest.mark.parametrize(
    "failure",
    [FileNotFoundError(), subprocess.TimeoutExpired("git", 1), None],
)
def test_environment_context_falls_back_without_distribution_or_branch(
    monkeypatch: pytest.MonkeyPatch, failure: Exception | None
) -> None:
    def missing_release() -> dict[str, str]:
        raise OSError("missing os-release")

    def git(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if failure is not None:
            raise failure
        return subprocess.CompletedProcess(command, 1, "", "")

    monkeypatch.setattr("platform.freedesktop_os_release", missing_release)
    monkeypatch.setattr("ezcli.context.get_operating_system", lambda: "Linux")
    monkeypatch.setattr("ezcli.context.subprocess.run", git)
    ctx = get_environment_context()
    assert ctx.os_distribution == "Linux"
    assert ctx.git_branch is None
    assert "git_branch" not in ctx.prompt_context()


def test_format_shell_path_home() -> None:
    home = Path.home()
    assert format_shell_path(home) == "~"


def test_format_shell_path_inside_home() -> None:
    home = Path.home()
    sub_path = home / "projects" / "test_app"
    assert format_shell_path(sub_path) == "~/projects/test_app"


def test_format_shell_path_non_home() -> None:
    test_path = Path("/var/log/system")
    formatted = format_shell_path(test_path)
    assert "\\" not in formatted
