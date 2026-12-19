"""build_history_record / record_to_entry against the real domain models."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ezcli.domain.models import (
    EnvironmentContext,
    ExecutionResult,
    ExecutionStatus,
    HistoryEntry,
    SafetyLevel,
    SafetyResult,
)
from ezcli.storage import (
    HistoryStore,
    JsonStore,
    StorageErrorCode,
    StorageValidationError,
    build_history_record,
    record_to_entry,
)
from ezcli.storage.history_mapping import FAILED_WITHOUT_EXIT_CODE

FIXTURES = Path(__file__).parent / "fixtures" / "storage"
ICT = timezone(timedelta(hours=7))
CONFIG_ID = "11111111-2222-4333-8444-555555555555"
RULE_ID = "9b2d4e6f-1234-4abc-8def-102030405060"
T0 = datetime(2026, 12, 18, 9, 0, 0, tzinfo=ICT)


@dataclass(frozen=True)
class FakeMatch:
    rule_id: str
    matched_text: str
    evaluated_at: datetime


def context() -> EnvironmentContext:
    return EnvironmentContext(
        context_id="c7b9d210-1a2b-4c3d-8e9f-001122334455",
        working_directory="/home/ha/EZcli",
        current_shell="/bin/bash",
        os_distribution="Ubuntu 24.04",
        git_branch="dev",
        captured_at=T0,
    )


def result(
    status: ExecutionStatus,
    level: SafetyLevel = SafetyLevel.SAFE,
    **kwargs: object,
) -> ExecutionResult:
    return ExecutionResult(status=status, safety=SafetyResult(level), **kwargs)  # type: ignore[arg-type]


def store(tmp_path: Path) -> HistoryStore:
    return HistoryStore(JsonStore(), tmp_path / "history.json")


# ------------------------------------------------------------------- mapping
def test_successful_run_keeps_output_exit_code_and_duration() -> None:
    record = build_history_record(
        prompt="p",
        command="ls",
        explanation="e",
        context=context(),
        result=result(
            ExecutionStatus.SUCCESS,
            stdout="a\n",
            stderr="",
            exit_code=0,
            execution_duration_ms=12,
        ),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0 + timedelta(seconds=1),
    )
    assert (record.stdout, record.stderr) == ("a\n", "")
    assert (record.exit_code, record.execution_duration_ms) == (0, 12)
    assert record.context_id == record.context.context_id
    assert record.matched_rules == ()


@pytest.mark.parametrize(
    "status",
    [ExecutionStatus.BLOCKED, ExecutionStatus.CANCELLED, ExecutionStatus.PENDING],
)
def test_commands_that_did_not_run_store_null_results(status: ExecutionStatus) -> None:
    # ExecutionResult defaults stdout/stderr to "" but PA03 wants null when not run
    level = (
        SafetyLevel.BLOCKED if status is ExecutionStatus.BLOCKED else SafetyLevel.SAFE
    )
    record = build_history_record(
        prompt="p",
        command="rm -rf /" if level is SafetyLevel.BLOCKED else "ls",
        explanation=None,
        context=context(),
        result=result(status, level),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0,
        matches=(FakeMatch(RULE_ID, "rm -rf /", T0),)
        if level is SafetyLevel.BLOCKED
        else (),
    )
    assert record.stdout is None
    assert record.stderr is None
    assert record.exit_code is None
    assert record.execution_duration_ms is None


def test_failed_run_without_exit_status_uses_the_documented_fallback() -> None:
    record = build_history_record(
        prompt="p",
        command="sleep 99",
        explanation=None,
        context=context(),
        result=result(
            ExecutionStatus.FAILED,
            stderr="timed out",
            exit_code=None,
            execution_duration_ms=30000,
        ),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0,
    )
    assert record.exit_code == FAILED_WITHOUT_EXIT_CODE
    assert record.stderr == "timed out"


def test_failed_run_keeps_its_real_exit_code() -> None:
    record = build_history_record(
        prompt="p",
        command="false",
        explanation=None,
        context=context(),
        result=result(
            ExecutionStatus.FAILED,
            exit_code=2,
            stdout="",
            stderr="x",
            execution_duration_ms=1,
        ),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0,
    )
    assert record.exit_code == 2


def test_run_without_a_measured_duration_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match="execution_duration_ms"):
        build_history_record(
            prompt="p",
            command="ls",
            explanation=None,
            context=context(),
            result=result(ExecutionStatus.SUCCESS, exit_code=0),
            config_id=CONFIG_ID,
            model_name="m",
            recorded_at=T0,
        )


@pytest.mark.parametrize(
    ("given", "stored"), [("", None), ("Lists files", "Lists files")]
)
def test_empty_explanation_is_stored_as_null(given: str, stored: str | None) -> None:
    record = build_history_record(
        prompt="p",
        command="ls",
        explanation=given,
        context=context(),
        result=result(ExecutionStatus.CANCELLED),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0,
    )
    assert record.explanation == stored


def test_matches_get_fresh_ids_and_the_parent_history_id() -> None:
    record = build_history_record(
        prompt="p",
        command="sudo find / -name x",
        explanation=None,
        context=context(),
        result=result(ExecutionStatus.CANCELLED, SafetyLevel.WARNING),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0 + timedelta(seconds=5),
        matches=(
            FakeMatch(RULE_ID, "sudo", T0 + timedelta(seconds=1)),
            FakeMatch(RULE_ID, "find", T0 + timedelta(seconds=2)),
        ),
    )
    ids = {m.match_id for m in record.matched_rules}
    assert len(ids) == 2
    assert {m.history_id for m in record.matched_rules} == {record.history_id}


# ------------------------------------------------------------ with the store
def test_request_is_saved_in_one_write_and_reloaded_after_restart(
    tmp_path: Path,
) -> None:
    record = build_history_record(
        prompt="Xóa thư mục build",
        command="rm -r build/",
        explanation="Xóa đệ quy",
        context=context(),
        result=result(ExecutionStatus.CANCELLED, SafetyLevel.WARNING),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0 + timedelta(seconds=9),
        matches=(FakeMatch(RULE_ID, "rm -r", T0 + timedelta(seconds=1)),),
    )
    store(tmp_path).append(record)
    reloaded = store(tmp_path).load()
    assert reloaded == [record]

    stored = json.loads((tmp_path / "history.json").read_text(encoding="utf-8"))[0]
    domain_context = context().to_dict()
    for key, value in domain_context.items():
        if key != "captured_at":
            assert stored["context"][key] == value
    assert re.fullmatch(r".*\+07:00", stored["context"]["captured_at"])


def test_domain_history_entry_view_matches_the_stored_record(tmp_path: Path) -> None:
    record = build_history_record(
        prompt="p",
        command="ls",
        explanation=None,
        context=context(),
        result=result(
            ExecutionStatus.SUCCESS,
            stdout="",
            stderr="",
            exit_code=0,
            execution_duration_ms=3,
        ),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0 + timedelta(seconds=1),
    )
    store(tmp_path).append(record)
    entry = record_to_entry(store(tmp_path).load()[0])
    assert entry == HistoryEntry(
        prompt="p",
        command="ls",
        timestamp=record.timestamp,
        safety=SafetyLevel.SAFE,
        status=ExecutionStatus.SUCCESS,
        exit_code=0,
    )


def test_recording_time_before_the_rule_evaluation_is_rejected(tmp_path: Path) -> None:
    record = build_history_record(
        prompt="p",
        command="sudo ls",
        explanation=None,
        context=context(),
        result=result(ExecutionStatus.CANCELLED, SafetyLevel.WARNING),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0 + timedelta(seconds=1),
        matches=(FakeMatch(RULE_ID, "sudo", T0 + timedelta(seconds=5)),),
    )
    with pytest.raises(StorageValidationError):
        store(tmp_path).append(record)
    assert (
        not (tmp_path / "history.json").exists()
        or json.loads((tmp_path / "history.json").read_text(encoding="utf-8")) == []
    )


def test_blocked_without_any_rule_match_is_refused_by_the_schema(
    tmp_path: Path,
) -> None:

    record = build_history_record(
        prompt="p",
        command=" ",
        explanation=None,
        context=context(),
        result=result(ExecutionStatus.BLOCKED, SafetyLevel.BLOCKED),
        config_id=CONFIG_ID,
        model_name="m",
        recorded_at=T0,
    )
    with pytest.raises(StorageValidationError) as info:
        store(tmp_path).append(record)
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID


# ----------------------------------------------- file written by the old store
LEGACY_V0 = FIXTURES / "migration" / "history_legacy_v0_domain_entry.json"


def test_file_written_by_the_old_store_is_refused_and_left_intact(
    tmp_path: Path,
) -> None:
    """The old ``history.HistoryStore`` wrote 6 fields; PA03 needs ids, context, etc.

    Those cannot be reconstructed without inventing data, so the new store reports
    ``E_SCHEMA_INVALID`` and never touches the file (storage_contract.md §6.2).
    """
    path = tmp_path / "history.json"
    original = LEGACY_V0.read_bytes()
    path.write_bytes(original)
    history = HistoryStore(JsonStore(), path)
    with pytest.raises(StorageValidationError) as info:
        history.load()
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert "history_id" in info.value.detail
    with pytest.raises(StorageValidationError):
        history.append(
            build_history_record(
                prompt="p",
                command="ls",
                explanation=None,
                context=context(),
                result=result(ExecutionStatus.CANCELLED),
                config_id=CONFIG_ID,
                model_name="m",
                recorded_at=T0,
            )
        )
    assert path.read_bytes() == original
    assert not list(tmp_path.glob("*.pre-migration"))
