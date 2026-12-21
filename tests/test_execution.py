"""Tests for controlled Bash command execution."""

import subprocess
from pathlib import Path
from unittest.mock import patch

from ezcli.domain.models import ExecutionStatus, SafetyLevel, SafetyResult
from ezcli.execution import ExecutionResult, execute_command


def test_execution_result_domain_contract() -> None:
    from ezcli.domain.models import ExecutionResult as DomainResult

    assert ExecutionResult is DomainResult


def test_blocked_command_is_not_executed() -> None:
    with patch("ezcli.execution.subprocess.run") as mock_run:
        result = execute_command("rm -rf /tmp/example", confirmed=True)

    assert result.status == ExecutionStatus.BLOCKED
    assert result.execution_duration_ms is None
    mock_run.assert_not_called()


def test_unconfirmed_command_is_not_executed() -> None:
    with patch("ezcli.execution.subprocess.run") as mock_run:
        result = execute_command("ls -la", confirmed=False)

    assert result.status == ExecutionStatus.CANCELLED
    assert result.execution_duration_ms is None
    mock_run.assert_not_called()


def test_warning_command_requires_confirmation() -> None:
    command = "chmod -R 755 demo"
    completed = subprocess.CompletedProcess([], 0, "", "")
    with patch("ezcli.execution.subprocess.run", return_value=completed) as mock_run:
        cancelled = execute_command(command, confirmed=False)
        assert cancelled.safety.level == SafetyLevel.WARNING
        assert cancelled.status == ExecutionStatus.CANCELLED
        assert cancelled.execution_duration_ms is None
        mock_run.assert_not_called()

        executed = execute_command(command, confirmed=True)
        assert executed.status == ExecutionStatus.SUCCESS
        mock_run.assert_called_once()


def test_new_warning_after_confirmation_requires_reconfirmation() -> None:
    updated_safety = SafetyResult(
        level=SafetyLevel.WARNING,
        reasons=("New warning rule matched.",),
    )

    with (
        patch("ezcli.execution.check_command", return_value=updated_safety),
        patch("ezcli.execution.subprocess.run") as mock_run,
    ):
        result = execute_command(
            "echo example",
            confirmed=True,
            confirmed_safety=SafetyResult(level=SafetyLevel.SAFE),
        )

    assert result.status == ExecutionStatus.CANCELLED
    assert result.safety == updated_safety
    assert "confirmation is required" in result.stderr.lower()
    mock_run.assert_not_called()


def test_confirmed_command_executes() -> None:
    completed = subprocess.CompletedProcess(
        args=["bash", "-c", "ls -la"],
        returncode=0,
        stdout="file.txt\n",
        stderr="",
    )

    with (
        patch("ezcli.execution.subprocess.run", return_value=completed) as mock_run,
        patch("ezcli.execution.monotonic_ns", side_effect=[1_000_000, 43_000_000]),
    ):
        result = execute_command("ls -la", confirmed=True)

    assert result.status == ExecutionStatus.SUCCESS
    assert result.safety.level == SafetyLevel.SAFE
    assert result.stdout == "file.txt\n"
    assert result.exit_code == 0
    assert result.execution_duration_ms == 42
    mock_run.assert_called_once()


def test_failed_command_returns_nonzero_exit_code() -> None:
    completed = subprocess.CompletedProcess(
        args=["bash", "-c", "false"],
        returncode=1,
        stdout="",
        stderr="failed",
    )

    with patch(
        "ezcli.execution.subprocess.run",
        return_value=completed,
    ):
        result = execute_command("false", confirmed=True)

    assert result.status == ExecutionStatus.FAILED
    assert result.exit_code == 1
    assert result.stderr == "failed"
    assert result.execution_duration_ms is not None
    assert result.execution_duration_ms >= 0


def test_execution_timeout_is_reported() -> None:
    with patch(
        "ezcli.execution.subprocess.run",
        side_effect=subprocess.TimeoutExpired(
            cmd=["bash", "-c", "sleep 60"],
            timeout=1,
            output=b"partial\n",
            stderr=b"diagnostic\n",
        ),
    ):
        result = execute_command(
            "sleep 60",
            confirmed=True,
            timeout=1,
        )

    assert result.status == ExecutionStatus.FAILED
    assert result.exit_code is None
    assert result.stdout == "partial\n"
    assert "diagnostic" in result.stderr
    assert "timed out" in result.stderr.lower()
    assert result.execution_duration_ms is not None
    assert result.execution_duration_ms >= 0


def test_bash_start_failure_has_duration() -> None:
    with patch("ezcli.execution.subprocess.run", side_effect=FileNotFoundError):
        result = execute_command("pwd", confirmed=True)

    assert result.status == ExecutionStatus.FAILED
    assert result.exit_code is None
    assert "Could not start Bash" in result.stderr
    assert result.execution_duration_ms is not None
    assert result.execution_duration_ms >= 0


def test_bash_smoke_in_requested_directory(tmp_path: Path) -> None:
    result = execute_command("pwd", confirmed=True, cwd=tmp_path)

    assert result.status == ExecutionStatus.SUCCESS
    assert result.stdout.strip() == str(tmp_path)
    assert result.execution_duration_ms is not None


def test_missing_working_directory_does_not_run_bash_elsewhere(tmp_path: Path) -> None:
    result = execute_command("pwd", confirmed=True, cwd=tmp_path / "removed")

    assert result.status == ExecutionStatus.FAILED
    assert result.stdout == ""
    assert result.exit_code is None
    assert "Could not start Bash" in result.stderr


def test_working_directory_is_passed_to_bash(tmp_path: Path) -> None:
    completed = subprocess.CompletedProcess(
        args=["bash", "-c", "pwd"],
        returncode=0,
        stdout=f"{tmp_path}\n",
        stderr="",
    )

    with patch(
        "ezcli.execution.subprocess.run",
        return_value=completed,
    ) as mock_run:
        execute_command("pwd", confirmed=True, cwd=tmp_path)

    assert mock_run.call_args.kwargs["cwd"] == tmp_path
