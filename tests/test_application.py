"""Tests for the application service."""

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from ezcli.application import CommandService
from ezcli.context import get_environment_context
from ezcli.domain.models import (
    EnvironmentContext,
    ExecutionResult,
    ExecutionStatus,
    GeneratedCommand,
    SafetyLevel,
)
from ezcli.llm import LLMResult
from ezcli.storage import create_history_recorder


def _service(tmp_path: Path) -> CommandService:
    """Service whose PA03 history and config live in a temporary directory."""
    recorder = create_history_recorder(
        config_path=tmp_path / "config.json",
        history_path=tmp_path / "history.json",
    )
    return CommandService(history_recorder=recorder)


def _snapshot() -> EnvironmentContext:
    """Fixed context so the tests do not depend on $SHELL or the host OS."""
    return EnvironmentContext(
        context_id="c7b9d210-1a2b-4c3d-8e9f-001122334455",
        working_directory=str(Path.cwd()),
        current_shell="/bin/bash",
        os_distribution="Ubuntu 24.04",
        git_branch=None,
        captured_at=datetime.now().astimezone(),
    )


def test_prepare_command_returns_safe_result(tmp_path: Path) -> None:
    service = _service(tmp_path)
    generated = GeneratedCommand(
        prompt="list files",
        command="ls -la",
    )

    snapshot = get_environment_context()
    with (
        patch(
            "ezcli.application.get_environment_context", return_value=snapshot
        ) as capture,
        patch.object(
            service._llm_client,
            "generate",
            return_value=LLMResult(success=True, content=generated.command),
        ) as mock_generate,
    ):
        prepared = service.prepare_command("list files")

    capture.assert_called_once_with()
    mock_generate.assert_called_once_with("list files", snapshot.prompt_context())
    assert prepared.context is snapshot
    assert prepared.generated == generated
    assert prepared.safety.level == SafetyLevel.SAFE


def test_prepare_command_does_not_execute_generated_command(tmp_path: Path) -> None:
    """Preparing a command must never invoke the command executor."""
    service = _service(tmp_path)

    with (
        patch.object(
            service._llm_client,
            "generate",
            return_value=LLMResult(success=True, content="echo safe"),
        ),
        patch("ezcli.execution.execute_command") as mock_execute,
    ):
        prepared = service.prepare_command("print safe")

    assert prepared.generated.command == "echo safe"
    mock_execute.assert_not_called()


def test_prepare_command_blocks_dangerous_command(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    generated = GeneratedCommand(
        prompt="delete files",
        command="rm -rf /tmp/example",
    )

    with patch.object(
        service._llm_client,
        "generate",
        return_value=LLMResult(success=True, content=generated.command),
    ):
        prepared = service.prepare_command("delete files")

    assert prepared.safety.level == SafetyLevel.BLOCKED


def test_record_outcome_saves_history(tmp_path: Path) -> None:
    service = _service(tmp_path)
    generated = GeneratedCommand(
        prompt="list files",
        command="ls -la",
    )

    with (
        patch("ezcli.application.get_environment_context", return_value=_snapshot()),
        patch.object(
            service._llm_client,
            "generate",
            return_value=LLMResult(success=True, content=generated.command),
        ),
    ):
        prepared = service.prepare_command("list files")

    result = ExecutionResult(
        status=ExecutionStatus.SUCCESS,
        safety=prepared.safety,
        stdout="total 0\n",
        stderr="",
        exit_code=0,
        execution_duration_ms=3,
    )
    record = service.record_outcome(prepared, result)

    records = service.history_view._store.load()

    assert record is not None
    assert len(records) == 1
    assert records[0].prompt == "list files"
    assert records[0].command == "ls -la"
    assert records[0].safety_level == SafetyLevel.SAFE
    assert records[0].status == ExecutionStatus.SUCCESS
    assert records[0].exit_code == 0
    assert records[0].stdout == "total 0\n"
    assert records[0].execution_duration_ms == 3
    assert records[0].context_id == prepared.context.context_id  # type: ignore[union-attr]


def test_record_outcome_appends_only_once_per_request(tmp_path: Path) -> None:
    service = _service(tmp_path)

    with (
        patch("ezcli.application.get_environment_context", return_value=_snapshot()),
        patch.object(
            service._llm_client,
            "generate",
            return_value=LLMResult(success=True, content="ls -la"),
        ),
    ):
        prepared = service.prepare_command("list files")

    result = ExecutionResult(
        status=ExecutionStatus.SUCCESS,
        safety=prepared.safety,
        exit_code=0,
        execution_duration_ms=1,
    )

    assert service.record_outcome(prepared, result) is not None
    assert service.record_outcome(prepared, result) is None
    assert len(service.history_view._store.load()) == 1
