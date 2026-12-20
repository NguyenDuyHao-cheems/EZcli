"""Map domain objects to and from ``HistoryRecord`` (storage_contract.md §11).

HAO-04 calls :func:`build_history_record` once per finished request, so the
snapshot, the execution result and the safety information land in a single write.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Final, Protocol

from ezcli.domain.models import (
    EnvironmentContext,
    ExecutionResult,
    ExecutionStatus,
    HistoryEntry,
)
from ezcli.storage.history_store import (
    NOT_RUN_STATUSES,
    HistoryRecord,
    HistoryStore,
    RuleMatchRecord,
)

# ``ExecutionResult.exit_code`` is None when a command was attempted but produced no
# exit status (launch error, timeout). PA03 only allows null for "did not run", and
# the contract accepts negative values, so use -1 until decision D2 fixes the value.
FAILED_WITHOUT_EXIT_CODE: Final = -1


class RuleMatchLike(Protocol):
    """What the safety checker reports for one matched rule (HANH-01 ``RuleMatch``)."""

    @property
    def rule_id(self) -> str: ...

    @property
    def matched_text(self) -> str: ...

    @property
    def evaluated_at(self) -> datetime: ...


def build_history_record(
    *,
    prompt: str,
    command: str,
    explanation: str | None,
    context: EnvironmentContext,
    result: ExecutionResult,
    config_id: str,
    model_name: str,
    recorded_at: datetime,
    matches: Sequence[RuleMatchLike] = (),
    history_id: str | None = None,
) -> HistoryRecord:
    """Combine one request's pieces into the PA03 ``HistoryEntry`` shape.

    ``recorded_at`` must be taken after the command finished (or was refused), so
    ``captured_at <= evaluated_at <= timestamp`` holds.
    """
    new_id = history_id or str(uuid.uuid4())
    ran = result.status.value not in NOT_RUN_STATUSES

    exit_code: int | None = None
    duration: int | None = None
    stdout: str | None = None
    stderr: str | None = None
    if ran:
        if result.execution_duration_ms is None:
            raise ValueError("a command that ran must have execution_duration_ms")
        duration = result.execution_duration_ms
        stdout, stderr = result.stdout, result.stderr
        exit_code = result.exit_code
        if exit_code is None:
            exit_code = (
                0
                if result.status is ExecutionStatus.SUCCESS
                else FAILED_WITHOUT_EXIT_CODE
            )

    return HistoryRecord(
        history_id=new_id,
        context_id=context.context_id,
        config_id=config_id,
        prompt=prompt,
        command=command,
        explanation=explanation or None,
        model_name=model_name,
        safety_level=result.safety.level,
        status=result.status,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        execution_duration_ms=duration,
        timestamp=recorded_at,
        context=context,
        matched_rules=tuple(
            RuleMatchRecord(
                match_id=str(uuid.uuid4()),
                history_id=new_id,
                rule_id=match.rule_id,
                matched_text=match.matched_text,
                evaluated_at=match.evaluated_at,
            )
            for match in matches
        ),
    )


def record_to_entry(record: HistoryRecord) -> HistoryEntry:
    """Project a stored record onto the existing 6-field domain ``HistoryEntry``.

    Lets current UI code that lists ``HistoryEntry`` keep working until the history
    UI (DUONG-03) reads ``HistoryRecord`` directly.
    """
    return HistoryEntry(
        prompt=record.prompt,
        command=record.command,
        timestamp=record.timestamp,
        safety=record.safety_level,
        status=record.status,
        exit_code=record.exit_code,
    )


class HistoryEntryView:
    """Read-only view with ``load() -> list[HistoryEntry]`` for existing UI code.

    ``/history`` formatting only needs the 6-field domain ``HistoryEntry``; this keeps
    it working on top of the PA03 store until DUONG-03 reads ``HistoryRecord``.
    """

    def __init__(self, store: HistoryStore) -> None:
        self._store = store

    def load(self) -> list[HistoryEntry]:
        return [record_to_entry(record) for record in self._store.load()]
