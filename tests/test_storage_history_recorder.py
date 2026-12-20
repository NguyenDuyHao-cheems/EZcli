"""HistoryRecorder: one PA03 record per request, appended exactly once."""

from __future__ import annotations

import errno
import json
import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ezcli.domain.models import (
    EnvironmentContext,
    ExecutionResult,
    ExecutionStatus,
    SafetyLevel,
    SafetyResult,
)
from ezcli.storage import (
    ConfigStore,
    HistoryEntryView,
    HistoryRecord,
    HistoryRecorder,
    HistoryStore,
    JsonStore,
    StorageErrorCode,
    StorageValidationError,
    StorageWriteError,
    create_history_recorder,
)

ICT = timezone(timedelta(hours=7))
T0 = datetime(2026, 12, 19, 10, 0, 0, tzinfo=ICT)
RULE_ID = "9b2d4e6f-1234-4abc-8def-102030405060"


@dataclass(frozen=True)
class FakeMatch:
    rule_id: str
    matched_text: str
    evaluated_at: datetime


class Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now


def context(n: int = 0) -> EnvironmentContext:
    return EnvironmentContext(
        context_id=f"c7b9d210-1a2b-4c3d-8e9f-0011223344{n:02d}",
        working_directory="/home/ha/EZcli",
        current_shell="/bin/bash",
        os_distribution="Ubuntu 24.04",
        git_branch=None,
        captured_at=T0,
    )


def ran() -> ExecutionResult:
    return ExecutionResult(
        status=ExecutionStatus.SUCCESS,
        safety=SafetyResult(SafetyLevel.SAFE),
        stdout="ok\n",
        stderr="",
        exit_code=0,
        execution_duration_ms=7,
    )


def entries(path: Path) -> list[dict[str, object]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


def make(tmp_path: Path, clock: Clock | None = None) -> tuple[HistoryRecorder, Clock]:
    clock = clock or Clock(T0 + timedelta(seconds=5))
    recorder = create_history_recorder(
        JsonStore(),
        config_path=tmp_path / "config.json",
        history_path=tmp_path / "history.json",
        clock=clock,
    )
    return recorder, clock


def record(
    recorder: HistoryRecorder,
    n: int = 0,
    *,
    command: str = "ls -la",
    result: ExecutionResult | None = None,
    matches: Sequence[FakeMatch] = (),
) -> HistoryRecord | None:
    return recorder.record(
        prompt="Liệt kê tệp",
        command=command,
        explanation="List files",
        context=context(n),
        result=result or ran(),
        matches=matches,
    )


def test_one_request_writes_exactly_one_pa03_record(tmp_path: Path) -> None:
    recorder, _ = make(tmp_path)
    saved = record(recorder)
    assert saved is not None
    assert len(entries(tmp_path / "history.json")) == 1


def test_config_id_and_model_name_come_from_config_json(tmp_path: Path) -> None:
    recorder, _ = make(tmp_path)
    ConfigStore(JsonStore(), tmp_path / "config.json").update(model_name="llama3.2:3b")
    record(recorder)
    stored = entries(tmp_path / "history.json")[0]
    config = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert stored["config_id"] == config["config_id"]
    assert stored["model_name"] == "llama3.2:3b"


def test_recording_the_same_request_twice_writes_once(tmp_path: Path) -> None:
    recorder, _ = make(tmp_path)
    assert record(recorder) is not None
    assert record(recorder) is None  # e.g. TUI and service both reporting the outcome
    assert len(entries(tmp_path / "history.json")) == 1


def test_different_requests_are_recorded_separately(tmp_path: Path) -> None:
    recorder, _ = make(tmp_path)
    record(recorder, 0)
    record(recorder, 1)
    assert len(entries(tmp_path / "history.json")) == 2


def test_timestamp_is_taken_when_recording(tmp_path: Path) -> None:
    clock = Clock(T0 + timedelta(seconds=42))
    recorder, _ = make(tmp_path, clock)
    record(recorder)
    assert entries(tmp_path / "history.json")[0]["timestamp"] == (
        "2026-12-19T10:00:42.000+07:00"
    )


def test_fifo_follows_max_history_entries_from_config(tmp_path: Path) -> None:
    recorder, _ = make(tmp_path)
    ConfigStore(JsonStore(), tmp_path / "config.json").update(max_history_entries=2)
    for n in range(4):
        record(recorder, n)
    stored = entries(tmp_path / "history.json")
    assert len(stored) == 2
    assert [e["context_id"] for e in stored] == [
        context(2).context_id,
        context(3).context_id,
    ]


def test_blocked_request_without_rule_match_is_not_written(tmp_path: Path) -> None:
    """Saving a blocked request needs ``matched_rules`` from HANH-02."""
    recorder, _ = make(tmp_path)
    blocked = ExecutionResult(
        status=ExecutionStatus.BLOCKED, safety=SafetyResult(SafetyLevel.BLOCKED)
    )
    with pytest.raises(StorageValidationError) as info:
        record(recorder, command="rm -rf /", result=blocked)
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    path = tmp_path / "history.json"
    assert not path.exists() or entries(path) == []


def test_blocked_request_with_its_rule_match_is_saved(tmp_path: Path) -> None:
    recorder, _ = make(tmp_path)
    blocked = ExecutionResult(
        status=ExecutionStatus.BLOCKED, safety=SafetyResult(SafetyLevel.BLOCKED)
    )
    saved = record(
        recorder,
        command="rm -rf /",
        result=blocked,
        matches=(FakeMatch(RULE_ID, "rm -rf /", T0 + timedelta(seconds=1)),),
    )
    assert saved is not None
    stored = entries(tmp_path / "history.json")[0]
    assert stored["status"] == "blocked"
    assert stored["stdout"] is None


def test_storage_failure_propagates_and_the_request_can_be_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorder, _ = make(tmp_path)
    original = os.replace
    failing = {"on": True}

    def flaky(src: object, dst: object) -> None:
        if failing["on"] and str(dst).endswith("history.json"):
            raise OSError(errno.ENOSPC, "No space left on device")
        original(src, dst)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "replace", flaky)
    with pytest.raises(StorageWriteError):
        record(recorder)
    failing["on"] = False
    assert record(recorder) is not None  # not marked as recorded after a failure
    assert len(entries(tmp_path / "history.json")) == 1


def test_integrity_check_passes_for_records_written_by_the_recorder(
    tmp_path: Path,
) -> None:
    recorder, _ = make(tmp_path)
    record(recorder)
    config = ConfigStore(JsonStore(), tmp_path / "config.json")
    HistoryStore(
        JsonStore(),
        tmp_path / "history.json",
        config_id=lambda: config.load().config_id,
    ).check_integrity()


def test_history_view_lists_domain_entries_oldest_first(tmp_path: Path) -> None:
    recorder, _ = make(tmp_path)
    record(recorder, 0, command="ls")
    record(recorder, 1, command="pwd")
    entries_ = HistoryEntryView(recorder.history).load()
    assert [e.command for e in entries_] == ["ls", "pwd"]
    assert entries_[0].safety is SafetyLevel.SAFE
    assert entries_[0].status is ExecutionStatus.SUCCESS
    assert entries_[0].exit_code == 0


def test_history_view_of_an_empty_store_is_empty(tmp_path: Path) -> None:
    recorder, _ = make(tmp_path)
    assert HistoryEntryView(recorder.history).load() == []
