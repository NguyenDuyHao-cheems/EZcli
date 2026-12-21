"""Tests for the application service."""

from __future__ import annotations

import errno
import json
import os
import subprocess
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from ezcli.application import CommandService, ExecutionOutcome, PreparedCommand
from ezcli.context import get_environment_context
from ezcli.domain.models import (
    CommandAlias,
    EnvironmentContext,
    ExecutionResult,
    ExecutionStatus,
    GeneratedCommand,
    SafetyLevel,
    SafetyResult,
)
from ezcli.llm import LLMResult
from ezcli.safety import AliasStore, SafetyRuleStore, check_command
from ezcli.safety.rules import DEFAULT_SAFETY_RULES
from ezcli.storage import (
    ConfigStore,
    JsonStore,
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    create_history_recorder,
)

ICT = timezone(timedelta(hours=7))


def _service(tmp_path: Path) -> CommandService:
    """Service whose PA03 history and config live in a temporary directory."""
    recorder = create_history_recorder(
        config_path=tmp_path / "config.json",
        history_path=tmp_path / "history.json",
    )
    return CommandService(history_recorder=recorder)


def _isolate_storage(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> tuple[Path, Path]:
    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    monkeypatch.setenv("EZCLI_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("EZCLI_DATA_DIR", str(data_dir))
    return config_dir, data_dir


def _snapshot(cwd: Path | None = None) -> EnvironmentContext:
    """Fixed context so the tests do not depend on $SHELL or the host OS."""
    return EnvironmentContext(
        context_id=str(uuid.uuid4()),
        working_directory=str(cwd if cwd is not None else Path.cwd()),
        current_shell="/bin/bash",
        os_distribution="Ubuntu 24.04",
        git_branch=None,
        captured_at=datetime.now().astimezone(),
    )


def _read_history(path: Path) -> list[dict[str, object]]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


def _read_aliases(path: Path) -> list[dict[str, object]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


def _warning_rule_by_name(name: str) -> int:
    for index, rule in enumerate(DEFAULT_SAFETY_RULES):
        if rule.rule_name == name:
            return index
    raise AssertionError(f"missing default rule {name!r}")


# ---------------------------------------------------------------------------
# HAO-04.1: Command preparation paths
# ---------------------------------------------------------------------------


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


def test_prepare_command_does_not_execute_generated_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preparing a command must never invoke the command executor or history."""
    _isolate_storage(monkeypatch, tmp_path)
    service = _service(tmp_path)

    with (
        patch("ezcli.application.get_environment_context", return_value=_snapshot()),
        patch.object(
            service._llm_client,
            "generate",
            return_value=LLMResult(success=True, content="echo safe"),
        ),
        patch("ezcli.application.execute_command") as mock_execute,
        patch("ezcli.execution.subprocess.run") as mock_run,
    ):
        prepared = service.prepare_command("print safe")

    assert prepared.generated.command == "echo safe"
    mock_execute.assert_not_called()
    mock_run.assert_not_called()
    assert not (tmp_path / "history.json").exists()


def test_prepare_command_blocks_dangerous_command(tmp_path: Path) -> None:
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
    assert len(prepared.safety.matched_rules) == 1


def test_prepare_existing_command_history_reload_and_alias_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()
    first_snapshot = _snapshot(tmp_path / "dir_a")
    second_snapshot = _snapshot(tmp_path / "dir_b")
    third_snapshot = _snapshot(tmp_path / "dir_c")

    with (
        patch(
            "ezcli.application.get_environment_context",
            side_effect=[first_snapshot, second_snapshot, third_snapshot],
        ) as capture,
        patch.object(service._llm_client, "generate") as mock_generate,
        patch.object(service._llm_client, "explain") as mock_explain,
        patch("ezcli.execution.subprocess.run") as mock_run,
    ):
        reloaded = service.prepare_existing_command(
            "  echo from history  ",
            prompt="original prompt",
        )
        aliased = service.prepare_existing_command(
            "chmod 777 script.sh",
            prompt="alias:openperms",
        )
        blocked_reload = service.prepare_existing_command(
            "rm -rf /tmp/demo",
            prompt="old dangerous prompt",
        )

    assert capture.call_count == 3
    mock_generate.assert_not_called()
    mock_explain.assert_not_called()
    mock_run.assert_not_called()

    assert reloaded.generated.prompt == "original prompt"
    assert reloaded.generated.command == "  echo from history  "
    assert reloaded.context is first_snapshot
    assert reloaded.safety.level == SafetyLevel.SAFE

    assert aliased.generated.prompt == "alias:openperms"
    assert aliased.generated.command == "chmod 777 script.sh"
    assert aliased.context is second_snapshot
    assert aliased.safety.level == SafetyLevel.WARNING
    assert len(aliased.safety.matched_rules) == 1

    assert blocked_reload.generated.prompt == "old dangerous prompt"
    assert blocked_reload.generated.command == "rm -rf /tmp/demo"
    assert blocked_reload.context is third_snapshot
    assert blocked_reload.safety.level == SafetyLevel.BLOCKED
    assert len(blocked_reload.safety.matched_rules) == 1
    assert not (tmp_path / "data" / "history.json").exists()


def test_update_prepared_command_retains_snapshot_reassesses_and_manages_explanation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()
    snapshot = _snapshot(tmp_path)
    original = PreparedCommand(
        generated=GeneratedCommand(
            prompt="list files",
            command="ls -la",
            explanation="Lists files with details.",
        ),
        safety=check_command("ls -la"),
        context=snapshot,
    )

    with (
        patch.object(service._llm_client, "generate") as mock_generate,
        patch.object(service._llm_client, "explain") as mock_explain,
        patch("ezcli.execution.subprocess.run") as mock_run,
    ):
        unchanged = service.update_prepared_command(original, "  ls -la  ")
        warned = service.update_prepared_command(original, "sudo ls -la")
        blocked = service.update_prepared_command(original, "rm -rf /tmp/demo")

        with pytest.raises(ValueError, match="blank"):
            service.update_prepared_command(original, "   ")
        with pytest.raises(ValueError, match="single-line"):
            service.update_prepared_command(original, "echo one\necho two")

    mock_generate.assert_not_called()
    mock_explain.assert_not_called()
    mock_run.assert_not_called()

    assert unchanged.context is snapshot
    assert unchanged.generated.explanation == "Lists files with details."
    assert unchanged.safety.level == SafetyLevel.SAFE

    assert warned.context is snapshot
    assert warned.generated.command == "sudo ls -la"
    assert warned.generated.explanation == ""
    assert warned.safety.level == SafetyLevel.WARNING

    assert blocked.context is snapshot
    assert blocked.generated.command == "rm -rf /tmp/demo"
    assert blocked.generated.explanation == ""
    assert blocked.safety.level == SafetyLevel.BLOCKED
    assert len(blocked.safety.matched_rules) == 1
    assert not (tmp_path / "data" / "history.json").exists()


# ---------------------------------------------------------------------------
# HAO-04.2: Execute one reviewed decision
# ---------------------------------------------------------------------------


def test_execute_prepared_requires_captured_context(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()
    no_context = PreparedCommand(
        generated=GeneratedCommand(prompt="hi", command="echo hi"),
        safety=check_command("echo hi"),
        context=None,
    )

    with (
        patch("ezcli.execution.subprocess.run") as mock_run,
        pytest.raises(ValueError, match="environment context"),
    ):
        service.execute_prepared(no_context, confirmed=True)

    mock_run.assert_not_called()


@pytest.mark.parametrize("command", ["echo safe", "chmod 777 f", "rm -rf /tmp/x"])
def test_execute_prepared_unconfirmed_makes_zero_bash_and_history_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    _, data_dir = _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()
    with patch("ezcli.application.get_environment_context", return_value=_snapshot()):
        prepared = service.prepare_existing_command(command, prompt="test")

    with patch("ezcli.execution.subprocess.run") as mock_run:
        outcome = service.execute_prepared(prepared, confirmed=False)

    assert isinstance(outcome, ExecutionOutcome)
    assert outcome.result.status == ExecutionStatus.CANCELLED
    assert outcome.history_error is None
    mock_run.assert_not_called()
    assert _read_history(data_dir / "history.json") == []


def test_execute_prepared_new_warning_defers_bash_and_history_until_reconfirmed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_dir, data_dir = _isolate_storage(monkeypatch, tmp_path)
    rule_store = SafetyRuleStore(config_dir / "safety_rules.json")
    rules = rule_store.ensure_defaults()
    sudo_index = _warning_rule_by_name("warn_sudo_privilege")
    disabled_rules = list(rules)
    disabled_rules[sudo_index] = rules[sudo_index].__class__(
        rule_id=rules[sudo_index].rule_id,
        rule_name=rules[sudo_index].rule_name,
        pattern=rules[sudo_index].pattern,
        level=rules[sudo_index].level,
        description=rules[sudo_index].description,
        is_enabled=False,
        created_at=rules[sudo_index].created_at,
    )
    rule_store.save(disabled_rules)

    service = CommandService()
    with patch(
        "ezcli.application.get_environment_context", return_value=_snapshot(tmp_path)
    ):
        prepared = service.prepare_existing_command("sudo echo hi", prompt="run sudo")
    assert prepared.safety.level == SafetyLevel.SAFE

    # Re-enable the warning rule before execution.
    rule_store.save(rules)

    completed = subprocess.CompletedProcess(
        ["bash", "-c", "sudo echo hi"], 0, "hi\n", ""
    )
    with patch("ezcli.execution.subprocess.run", return_value=completed) as mock_run:
        recheck = service.execute_prepared(prepared, confirmed=True)
        assert recheck.result.status == ExecutionStatus.CANCELLED
        assert recheck.result.safety.level == SafetyLevel.WARNING
        assert len(recheck.result.safety.matched_rules) == 1
        assert recheck.history_error is None
        mock_run.assert_not_called()
        assert _read_history(data_dir / "history.json") == []

        renewed = PreparedCommand(
            generated=prepared.generated,
            safety=recheck.result.safety,
            context=prepared.context,
        )
        executed = service.execute_prepared(renewed, confirmed=True)

    assert executed.result.status == ExecutionStatus.SUCCESS
    assert executed.history_error is None
    mock_run.assert_called_once()
    assert mock_run.call_args.kwargs["cwd"] == tmp_path
    stored = _read_history(data_dir / "history.json")
    assert len(stored) == 1
    assert stored[0]["safety_level"] == "warning"
    matched = stored[0]["matched_rules"]
    assert isinstance(matched, list)
    assert len(matched) == 1
    assert matched[0]["rule_id"] == rules[sudo_index].rule_id


def test_execute_prepared_refuses_reviewed_blocked_and_execution_time_blocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, data_dir = _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()

    # Case 1: Reviewed as BLOCKED, even if execution-time check would say SAFE.
    with patch(
        "ezcli.application.get_environment_context", return_value=_snapshot(tmp_path)
    ):
        reviewed_blocked = service.prepare_existing_command(
            "rm -rf /tmp/demo",
            prompt="danger",
        )
    assert reviewed_blocked.safety.level == SafetyLevel.BLOCKED

    with (
        patch(
            "ezcli.execution.check_command", return_value=SafetyResult(SafetyLevel.SAFE)
        ),
        patch("ezcli.execution.subprocess.run") as mock_run,
    ):
        outcome = service.execute_prepared(reviewed_blocked, confirmed=True)

    assert outcome.result.status == ExecutionStatus.BLOCKED
    assert outcome.history_error is None
    mock_run.assert_not_called()

    # Case 2: Reviewed as SAFE, reclassified BLOCKED at execution time.
    with patch(
        "ezcli.application.get_environment_context", return_value=_snapshot(tmp_path)
    ):
        reviewed_safe = service.prepare_existing_command(
            "rm -rf /tmp/later",
            prompt="was safe",
        )
    # Force reviewed safety to SAFE to simulate a new block rule at execution.
    reviewed_safe = PreparedCommand(
        generated=reviewed_safe.generated,
        safety=SafetyResult(SafetyLevel.SAFE),
        context=reviewed_safe.context,
    )
    with patch("ezcli.execution.subprocess.run") as mock_run:
        outcome2 = service.execute_prepared(reviewed_safe, confirmed=True)

    assert outcome2.result.status == ExecutionStatus.BLOCKED
    assert outcome2.history_error is None
    mock_run.assert_not_called()

    stored = _read_history(data_dir / "history.json")
    assert len(stored) == 2
    for entry in stored:
        assert entry["status"] == "blocked"
        assert entry["safety_level"] == "blocked"
        assert entry["exit_code"] is None
        assert entry["stdout"] is None
        assert entry["stderr"] is None
        assert entry["execution_duration_ms"] is None
        matched = entry["matched_rules"]
        assert isinstance(matched, list)
        assert len(matched) == 1


def test_execute_prepared_runs_safe_failure_and_timeout_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, data_dir = _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()
    cwd = tmp_path / "work"
    cwd.mkdir()

    # Non-zero exit code
    with patch(
        "ezcli.application.get_environment_context", return_value=_snapshot(cwd)
    ):
        prepared_fail = service.prepare_existing_command("false", prompt="fail cmd")
    completed_fail = subprocess.CompletedProcess(["bash", "-c", "false"], 2, "", "boom")
    with patch("ezcli.execution.subprocess.run", return_value=completed_fail) as spy:
        fail_outcome = service.execute_prepared(prepared_fail, confirmed=True)
    spy.assert_called_once()
    assert spy.call_args.kwargs["cwd"] == cwd
    assert fail_outcome.result.status == ExecutionStatus.FAILED
    assert fail_outcome.result.exit_code == 2
    assert fail_outcome.history_error is None

    # Timeout
    with patch(
        "ezcli.application.get_environment_context", return_value=_snapshot(cwd)
    ):
        prepared_timeout = service.prepare_existing_command(
            "sleep 60", prompt="slow cmd"
        )
    with patch(
        "ezcli.execution.subprocess.run",
        side_effect=subprocess.TimeoutExpired(
            ["bash", "-c", "sleep 60"], 30, output=b"part", stderr=b"err"
        ),
    ) as spy:
        timeout_outcome = service.execute_prepared(prepared_timeout, confirmed=True)
    spy.assert_called_once()
    assert timeout_outcome.result.status == ExecutionStatus.FAILED
    assert "timed out" in timeout_outcome.result.stderr.lower()
    assert timeout_outcome.history_error is None

    stored = _read_history(data_dir / "history.json")
    assert len(stored) == 2
    assert stored[0]["status"] == "failed"
    assert stored[0]["exit_code"] == 2
    assert stored[0]["stderr"] == "boom"
    assert stored[0]["matched_rules"] == []
    assert stored[1]["status"] == "failed"
    assert stored[1]["exit_code"] == -1
    assert stored[1]["stdout"] == "part"
    assert isinstance(stored[1]["execution_duration_ms"], int)


def test_execute_prepared_surfaces_safety_store_read_error_before_bash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_dir, data_dir = _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()
    with patch(
        "ezcli.application.get_environment_context", return_value=_snapshot(tmp_path)
    ):
        prepared = service.prepare_existing_command("echo hi", prompt="hi")

    config_dir.mkdir(parents=True, exist_ok=True)
    rules_path = config_dir / "safety_rules.json"
    rules_path.write_text("{corrupt", encoding="utf-8")

    with (
        patch("ezcli.execution.subprocess.run") as mock_run,
        pytest.raises(StorageReadError) as exc_info,
    ):
        service.execute_prepared(prepared, confirmed=True)

    assert exc_info.value.code is StorageErrorCode.JSON_MALFORMED
    mock_run.assert_not_called()
    assert rules_path.read_text(encoding="utf-8") == "{corrupt"
    assert _read_history(data_dir / "history.json") == []


# ---------------------------------------------------------------------------
# HAO-04.3: Persist PA03 fields, FK/eviction wiring, and retry
# ---------------------------------------------------------------------------


def test_execute_prepared_persists_all_pa03_fields_including_multi_warnings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_dir, data_dir = _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()
    command = "sudo chmod 777 script.sh"
    snapshot = _snapshot(tmp_path)
    with patch("ezcli.application.get_environment_context", return_value=snapshot):
        prepared = service.prepare_existing_command(command, prompt="open perms")
    prepared = PreparedCommand(
        generated=GeneratedCommand(
            prompt=prepared.generated.prompt,
            command=prepared.generated.command,
            explanation="Changes file permissions with sudo.",
        ),
        safety=prepared.safety,
        context=prepared.context,
    )
    assert prepared.safety.level == SafetyLevel.WARNING
    assert len(prepared.safety.matched_rules) >= 2

    completed = subprocess.CompletedProcess(["bash", "-c", command], 0, "done\n", "")
    with patch("ezcli.execution.subprocess.run", return_value=completed):
        outcome = service.execute_prepared(prepared, confirmed=True)

    assert outcome.history_error is None
    stored = _read_history(data_dir / "history.json")
    assert len(stored) == 1
    entry = stored[0]
    config = json.loads((config_dir / "config.json").read_text(encoding="utf-8"))

    assert entry["config_id"] == config["config_id"]
    assert entry["model_name"] == config["model_name"]
    assert entry["context_id"] == snapshot.context_id
    assert isinstance(entry["context"], dict)
    assert entry["context"]["context_id"] == snapshot.context_id
    assert entry["prompt"] == "open perms"
    assert entry["command"] == command
    assert entry["explanation"] == "Changes file permissions with sudo."
    assert entry["safety_level"] == "warning"
    assert entry["status"] == "success"
    assert entry["exit_code"] == 0
    assert entry["stdout"] == "done\n"
    assert entry["stderr"] == ""
    assert isinstance(entry["execution_duration_ms"], int)
    assert isinstance(entry["timestamp"], str)

    expected_rule_ids = [match.rule_id for match in outcome.result.safety.matched_rules]
    persisted_matches = entry["matched_rules"]
    assert isinstance(persisted_matches, list)
    assert [m["rule_id"] for m in persisted_matches] == expected_rule_ids
    for m in persisted_matches:
        assert m["history_id"] == entry["history_id"]
        assert m["matched_text"] in command
        assert isinstance(m["match_id"], str)
        assert isinstance(m["evaluated_at"], str)


def test_default_store_validates_rule_fk_and_clears_evicted_alias_source(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_dir, data_dir = _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()
    ConfigStore(JsonStore(), config_dir / "config.json").update(max_history_entries=1)

    completed = subprocess.CompletedProcess(["bash", "-c", "echo first"], 0, "1\n", "")
    with (
        patch(
            "ezcli.application.get_environment_context",
            return_value=_snapshot(tmp_path),
        ),
        patch("ezcli.execution.subprocess.run", return_value=completed),
    ):
        first = service.prepare_existing_command("echo first", prompt="first")
        service.execute_prepared(first, confirmed=True)

    first_history_id = str(_read_history(data_dir / "history.json")[0]["history_id"])
    now = datetime.now().astimezone()
    alias_store = AliasStore(config_dir / "aliases.json")
    alias_store.upsert(
        CommandAlias(
            alias_id=str(uuid.uuid4()),
            alias_name="sayfirst",
            command="echo first",
            description="Created from first history entry",
            source_history_id=first_history_id,
            created_at=now,
            updated_at=now,
        )
    )

    # Second command evicts the first history record; alias FK must become null.
    with (
        patch(
            "ezcli.application.get_environment_context",
            return_value=_snapshot(tmp_path),
        ),
        patch("ezcli.execution.subprocess.run", return_value=completed),
    ):
        second = service.prepare_existing_command("echo second", prompt="second")
        service.execute_prepared(second, confirmed=True)

    stored_history = _read_history(data_dir / "history.json")
    assert len(stored_history) == 1
    assert stored_history[0]["command"] == "echo second"
    aliases = _read_aliases(config_dir / "aliases.json")
    assert len(aliases) == 1
    assert aliases[0]["source_history_id"] is None

    # Unknown rule_id is rejected by the default rule-ID FK lookup.
    with patch(
        "ezcli.application.get_environment_context", return_value=_snapshot(tmp_path)
    ):
        third = service.prepare_existing_command("rm -rf /tmp/bad", prompt="bad")
    bad_match = third.safety.matched_rules[0].__class__(
        rule_id=str(uuid.uuid4()),
        rule_name="ghost_rule",
        level=SafetyLevel.BLOCKED,
        description="unknown",
        matched_text="rm -rf /tmp/bad",
        evaluated_at=datetime.now().astimezone(),
    )
    bad_result = ExecutionResult(
        status=ExecutionStatus.BLOCKED,
        safety=SafetyResult(
            level=SafetyLevel.BLOCKED,
            reasons=("unknown",),
            matched_rules=(bad_match,),
        ),
    )
    with pytest.raises(StorageValidationError) as exc_info:
        service.record_outcome(third, bad_result)
    assert exc_info.value.code is StorageErrorCode.FK_MISSING


def test_execute_prepared_append_failure_returns_result_and_retries_record_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, data_dir = _isolate_storage(monkeypatch, tmp_path)
    service = CommandService()
    with patch(
        "ezcli.application.get_environment_context", return_value=_snapshot(tmp_path)
    ):
        prepared = service.prepare_existing_command("echo retry", prompt="retry me")

    real_replace = os.replace
    fail_state = {"history": True}

    def flaky_replace(src: object, dst: object) -> None:
        if fail_state["history"] and str(dst).endswith("history.json"):
            raise OSError(errno.ENOSPC, "No space left on device")
        real_replace(src, dst)  # type: ignore[arg-type]

    completed = subprocess.CompletedProcess(
        ["bash", "-c", "echo retry"], 0, "retry\n", ""
    )
    monkeypatch.setattr(os, "replace", flaky_replace)
    with patch("ezcli.execution.subprocess.run", return_value=completed) as mock_run:
        outcome = service.execute_prepared(prepared, confirmed=True)

        assert outcome.result.status == ExecutionStatus.SUCCESS
        assert outcome.result.stdout == "retry\n"
        assert outcome.result.exit_code == 0
        assert outcome.history_error is not None
        assert "No space left on device" in outcome.history_error
        assert _read_history(data_dir / "history.json") == []

        fail_state["history"] = False
        retried = service.record_outcome(prepared, outcome.result)
        duplicate = service.record_outcome(prepared, outcome.result)

    mock_run.assert_called_once()
    assert retried is not None
    assert duplicate is None
    stored = _read_history(data_dir / "history.json")
    assert len(stored) == 1
    assert stored[0]["context_id"] == prepared.context.context_id  # type: ignore[union-attr]
    assert stored[0]["stdout"] == "retry\n"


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
