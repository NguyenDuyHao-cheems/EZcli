"""``history.json`` store.

* One append = one atomic write of the whole file.
* FIFO: the oldest entries are dropped once ``max_history_entries`` is exceeded.
* Reads migrate legacy shapes in memory; the file is only rewritten by the next
  append, and ``<name>.pre-migration`` is saved first.
* Order in the file is write order, oldest first. "Newest first" is the job of
  the history service.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

from ezcli.domain.models import EnvironmentContext, ExecutionStatus, SafetyLevel
from ezcli.storage.errors import (
    SchemaViolation,
    StorageError,
    StorageErrorCode,
    StorageValidationError,
)
from ezcli.storage.json_store import JsonStore, JsonValue
from ezcli.storage.paths import storage_path
from ezcli.storage.validation import (
    format_timestamp,
    is_int,
    is_uuid4,
    parse_timestamp,
    require_array,
    require_keys,
    violation,
)

HISTORY_FILENAME: Final = "history.json"
DEFAULT_MAX_ENTRIES: Final = 1000

SAFETY_LEVELS: Final = ("safe", "warning", "blocked")
STATUSES: Final = ("pending", "success", "failed", "cancelled", "blocked")
NOT_RUN_STATUSES: Final = ("pending", "cancelled", "blocked")

HISTORY_KEYS: Final = (
    "history_id",
    "context_id",
    "config_id",
    "prompt",
    "command",
    "explanation",
    "model_name",
    "safety_level",
    "status",
    "exit_code",
    "stdout",
    "stderr",
    "execution_duration_ms",
    "timestamp",
    "context",
    "matched_rules",
)
CONTEXT_KEYS: Final = (
    "context_id",
    "working_directory",
    "current_shell",
    "os_distribution",
    "git_branch",
    "captured_at",
)
MATCH_KEYS: Final = (
    "match_id",
    "history_id",
    "rule_id",
    "matched_text",
    "evaluated_at",
)


# ---------------------------------------------------------------- validation
def _text(obj: Mapping[str, object], key: str, where: str) -> str:
    value = obj[key]
    if not isinstance(value, str) or not value.strip():
        violation(f"{where}.{key}: must be a non-empty string")
    return value


def _uuid(obj: Mapping[str, object], key: str, where: str) -> str:
    value = obj[key]
    if not isinstance(value, str) or not is_uuid4(value):
        violation(f"{where}.{key}: must be a UUID v4")
    return value


def _check_run_fields(entry: Mapping[str, object], where: str) -> None:
    status = entry["status"]
    run = (
        entry["exit_code"],
        entry["stdout"],
        entry["stderr"],
        entry["execution_duration_ms"],
    )
    if status in NOT_RUN_STATUSES:
        if any(value is not None for value in run):
            violation(
                f"{where}: status={status} requires exit_code, stdout, stderr and "
                "execution_duration_ms to be null"
            )
        return
    exit_code, stdout, stderr, duration = run
    if not is_int(exit_code) or not isinstance(exit_code, int) or exit_code > 255:
        violation(f"{where}.exit_code: integer <= 255 (negative = signal)")
    if not isinstance(stdout, str) or not isinstance(stderr, str):
        violation(f'{where}: stdout and stderr must be strings ("" allowed)')
    if not is_int(duration) or not isinstance(duration, int) or duration < 0:
        violation(f"{where}.execution_duration_ms: integer >= 0")
    if status == "success" and exit_code != 0:
        violation(f"{where}: status=success requires exit_code = 0")
    if status == "failed" and exit_code == 0:
        violation(f"{where}: status=failed requires exit_code != 0")


def _validate_entry(
    index: int,
    entry: object,
    seen_history: set[str],
    seen_context: set[str],
    seen_match: set[str],
) -> None:
    where = f"history[{index}]"
    if not isinstance(entry, dict):
        violation(f"{where}: must be an object")
    require_keys(entry, HISTORY_KEYS, where)
    history_id = _uuid(entry, "history_id", where)
    context_id = _uuid(entry, "context_id", where)
    _uuid(entry, "config_id", where)
    _text(entry, "prompt", where)
    command = _text(entry, "command", where)
    _text(entry, "model_name", where)
    if "\n" in command or "\r" in command:
        violation(f"{where}.command: must be a single line")
    if entry["explanation"] is not None and not isinstance(entry["explanation"], str):
        violation(f"{where}.explanation: string or null")
    if entry["safety_level"] not in SAFETY_LEVELS:
        violation(f"{where}.safety_level: one of {SAFETY_LEVELS}")
    if entry["status"] not in STATUSES:
        violation(f"{where}.status: one of {STATUSES}")
    _check_run_fields(entry, where)

    safety = entry["safety_level"]
    if (safety == "blocked") != (entry["status"] == "blocked"):
        violation(f"{where}: safety_level=blocked if and only if status=blocked")
    matches = entry["matched_rules"]
    if not isinstance(matches, list):
        violation(f"{where}.matched_rules: must be an array")
    if safety == "safe" and matches:
        violation(f"{where}: safety_level=safe requires matched_rules = []")
    if safety == "blocked" and len(matches) != 1:
        violation(f"{where}: safety_level=blocked requires exactly one match")

    context = entry["context"]
    if not isinstance(context, dict):
        violation(f"{where}.context: must be an object")
    require_keys(context, CONTEXT_KEYS, f"{where}.context")
    if _uuid(context, "context_id", f"{where}.context") != context_id:
        violation(f"{where}: context.context_id must equal context_id")
    for key in ("working_directory", "current_shell", "os_distribution"):
        _text(context, key, f"{where}.context")
    if context["git_branch"] is not None and not isinstance(context["git_branch"], str):
        violation(f"{where}.context.git_branch: string or null")
    captured = parse_timestamp(context["captured_at"], f"{where}.context.captured_at")
    recorded = parse_timestamp(entry["timestamp"], f"{where}.timestamp")
    if captured > recorded:
        violation(f"{where}: captured_at must not be later than timestamp")

    for position, match in enumerate(matches):
        mwhere = f"{where}.matched_rules[{position}]"
        if not isinstance(match, dict):
            violation(f"{mwhere}: must be an object")
        require_keys(match, MATCH_KEYS, mwhere)
        match_id = _uuid(match, "match_id", mwhere)
        _uuid(match, "rule_id", mwhere)
        if _uuid(match, "history_id", mwhere) != history_id:
            violation(f"{mwhere}.history_id must equal history_id")
        matched_text = _text(match, "matched_text", mwhere)
        if matched_text not in command:
            violation(f"{mwhere}.matched_text is not part of command")
        evaluated = parse_timestamp(match["evaluated_at"], f"{mwhere}.evaluated_at")
        if not captured <= evaluated <= recorded:
            violation(f"{mwhere}: captured_at <= evaluated_at <= timestamp violated")
        if match_id in seen_match:
            violation(f"duplicate match_id {match_id}", StorageErrorCode.DUPLICATE_PK)
        seen_match.add(match_id)

    for key, value, seen in (
        ("history_id", history_id, seen_history),
        ("context_id", context_id, seen_context),
    ):
        if value in seen:
            violation(f"duplicate {key} {value}", StorageErrorCode.DUPLICATE_PK)
        seen.add(value)


def validate_history(data: object) -> None:
    """Raise ``SchemaViolation`` unless ``data`` is a valid ``history.json``."""
    entries = require_array(data, "history")
    seen_history: set[str] = set()
    seen_context: set[str] = set()
    seen_match: set[str] = set()
    for index, entry in enumerate(entries):
        _validate_entry(index, entry, seen_history, seen_context, seen_match)


# ----------------------------------------------------------------- migration
def migrate_history(data: JsonValue) -> tuple[JsonValue, bool]:
    """Additive, idempotent normalisation (storage_contract.md §6).

    Missing nullable fields become ``null``, a missing ``matched_rules`` becomes
    ``[]``. Unknown fields are kept; required non-null fields are never invented.
    Returns the normalised copy and whether anything changed.
    """
    if not isinstance(data, list):
        return data, False
    migrated = copy.deepcopy(data)
    for entry in migrated:
        if not isinstance(entry, dict):
            continue
        entry.setdefault("explanation", None)
        entry.setdefault("matched_rules", [])
        context = entry.get("context")
        if isinstance(context, dict):
            context.setdefault("git_branch", None)
    return migrated, migrated != data


def _validate_after_migration(data: JsonValue) -> None:
    migrated, _ = migrate_history(data)
    validate_history(migrated)


# -------------------------------------------------------------------- models
def _opt_str(value: object) -> str | None:
    return None if value is None else str(value)


def _opt_int(value: object) -> int | None:
    return None if value is None else int(str(value))


def context_to_dict(context: EnvironmentContext) -> dict[str, JsonValue]:
    """Serialise the domain snapshot with PA03 names and contract timestamps."""
    return {
        "context_id": context.context_id,
        "working_directory": context.working_directory,
        "current_shell": context.current_shell,
        "os_distribution": context.os_distribution,
        "git_branch": context.git_branch,
        "captured_at": format_timestamp(context.captured_at),
    }


def context_from_dict(data: Mapping[str, object]) -> EnvironmentContext:
    """Build the domain snapshot from a validated ``context`` object."""
    return EnvironmentContext(
        context_id=str(data["context_id"]),
        working_directory=str(data["working_directory"]),
        current_shell=str(data["current_shell"]),
        os_distribution=str(data["os_distribution"]),
        git_branch=_opt_str(data["git_branch"]),
        captured_at=parse_timestamp(data["captured_at"], "context.captured_at"),
    )


@dataclass(frozen=True)
class RuleMatchRecord:
    """One ``HistoryRuleMatch`` (PA03)."""

    match_id: str
    history_id: str
    rule_id: str
    matched_text: str
    evaluated_at: datetime

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "match_id": self.match_id,
            "history_id": self.history_id,
            "rule_id": self.rule_id,
            "matched_text": self.matched_text,
            "evaluated_at": format_timestamp(self.evaluated_at),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> RuleMatchRecord:
        return cls(
            match_id=str(data["match_id"]),
            history_id=str(data["history_id"]),
            rule_id=str(data["rule_id"]),
            matched_text=str(data["matched_text"]),
            evaluated_at=parse_timestamp(data["evaluated_at"], "match.evaluated_at"),
        )


@dataclass(frozen=True)
class HistoryRecord:
    """One ``HistoryEntry`` exactly as PA03 stores it (storage_contract.md §2.1)."""

    history_id: str
    context_id: str
    config_id: str
    prompt: str
    command: str
    explanation: str | None
    model_name: str
    safety_level: SafetyLevel
    status: ExecutionStatus
    exit_code: int | None
    stdout: str | None
    stderr: str | None
    execution_duration_ms: int | None
    timestamp: datetime
    context: EnvironmentContext
    matched_rules: tuple[RuleMatchRecord, ...] = ()

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "history_id": self.history_id,
            "context_id": self.context_id,
            "config_id": self.config_id,
            "prompt": self.prompt,
            "command": self.command,
            "explanation": self.explanation,
            "model_name": self.model_name,
            "safety_level": self.safety_level.value,
            "status": self.status.value,
            "exit_code": self.exit_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "execution_duration_ms": self.execution_duration_ms,
            "timestamp": format_timestamp(self.timestamp),
            "context": context_to_dict(self.context),
            "matched_rules": [match.to_dict() for match in self.matched_rules],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> HistoryRecord:
        """Build from an entry that already passed :func:`validate_history`."""
        context = data["context"]
        matches = data["matched_rules"]
        if not isinstance(context, dict) or not isinstance(matches, list):
            raise TypeError("entry was not validated")
        return cls(
            history_id=str(data["history_id"]),
            context_id=str(data["context_id"]),
            config_id=str(data["config_id"]),
            prompt=str(data["prompt"]),
            command=str(data["command"]),
            explanation=_opt_str(data["explanation"]),
            model_name=str(data["model_name"]),
            safety_level=SafetyLevel(str(data["safety_level"])),
            status=ExecutionStatus(str(data["status"])),
            exit_code=_opt_int(data["exit_code"]),
            stdout=_opt_str(data["stdout"]),
            stderr=_opt_str(data["stderr"]),
            execution_duration_ms=_opt_int(data["execution_duration_ms"]),
            timestamp=parse_timestamp(data["timestamp"], "history.timestamp"),
            context=context_from_dict(context),
            matched_rules=tuple(RuleMatchRecord.from_dict(m) for m in matches),
        )


# --------------------------------------------------------------------- store
def _empty() -> JsonValue:
    return []


class HistoryStore:
    """Append-only history with FIFO trimming.

    ``max_entries`` is usually ``lambda: config_store.load().max_history_entries``.
    ``config_id`` and ``rule_ids`` enable the foreign-key checks done when writing
    (storage_contract.md §3.1). ``on_evicted`` receives the ``history_id`` values
    dropped by FIFO, *after* the history file was written (decision D11), so the
    alias store can reset ``source_history_id``.
    """

    def __init__(
        self,
        store: JsonStore,
        path: Path | None = None,
        *,
        max_entries: Callable[[], int] | None = None,
        config_id: Callable[[], str] | None = None,
        rule_ids: Callable[[], Collection[str]] | None = None,
        on_evicted: Callable[[Sequence[str]], None] | None = None,
    ) -> None:
        self._store = store
        self._path = path if path is not None else storage_path(HISTORY_FILENAME)
        self._max_entries = max_entries
        self._config_id = config_id
        self._rule_ids = rule_ids
        self._on_evicted = on_evicted
        self._pending_evicted: list[str] = []

    @property
    def path(self) -> Path:
        return self._path

    @property
    def pending_evicted(self) -> tuple[str, ...]:
        """Evicted ids whose ``on_evicted`` callback failed; retried on next append."""
        return tuple(self._pending_evicted)

    def _limit(self) -> int:
        requested = self._max_entries() if self._max_entries else DEFAULT_MAX_ENTRIES
        return max(1, min(requested, DEFAULT_MAX_ENTRIES))

    def _read_entries(self) -> tuple[list[JsonValue], bool]:
        data = self._store.load(
            self._path, default_factory=_empty, validate=_validate_after_migration
        )
        return self._migrated(data)

    @staticmethod
    def _migrated(data: JsonValue) -> tuple[list[JsonValue], bool]:
        migrated, changed = migrate_history(data)
        if not isinstance(migrated, list):  # pragma: no cover - validated above
            raise TypeError("history root is not an array")
        return migrated, changed

    # ------------------------------------------------------------------ read
    def load(self) -> list[HistoryRecord]:
        """All entries, oldest first. Creates ``[]`` on first run; never rewrites."""
        entries, _ = self._read_entries()
        return [HistoryRecord.from_dict(_as_mapping(entry)) for entry in entries]

    def load_snapshot(self) -> list[HistoryRecord]:
        data = self._store.load_existing(self._path, validate=_validate_after_migration)
        if data is None:
            return []
        entries, _ = self._migrated(data)
        return [HistoryRecord.from_dict(_as_mapping(entry)) for entry in entries]

    def get(self, history_id: str) -> HistoryRecord | None:
        for record in self.load():
            if record.history_id == history_id:
                return record
        return None

    def check_integrity(self) -> None:
        """Check config and rule foreign keys of every entry (needs the providers)."""
        for record in self.load():
            self._check_references(record)

    # ----------------------------------------------------------------- write
    def append(self, record: HistoryRecord) -> HistoryRecord:
        """Validate and persist ``record`` with one atomic write, applying FIFO."""
        entries, migrated = self._read_entries()
        self._check_references(record)
        try:
            new_entry = record.to_dict()
        except ValueError as ex:
            raise StorageValidationError(
                StorageErrorCode.SCHEMA_INVALID, self._path, f"cannot serialise: {ex}"
            ) from ex
        updated = [*entries, new_entry]
        limit = self._limit()
        evicted: list[str] = []
        if len(updated) > limit:
            evicted = [_entry_id(entry) for entry in updated[: len(updated) - limit]]
            updated = updated[len(updated) - limit :]
        try:
            validate_history(updated)
        except SchemaViolation as ex:
            raise StorageValidationError(ex.code, self._path, ex.detail) from ex
        if migrated:
            self._store.backup_once(self._path)
        self._store.write(self._path, updated, validate=_validate_after_migration)
        self._notify_evicted(evicted)
        return record

    def _notify_evicted(self, evicted: list[str]) -> None:
        ids = [*self._pending_evicted, *evicted]
        if not ids or self._on_evicted is None:
            return
        try:
            self._on_evicted(ids)
        except StorageError:
            self._pending_evicted = ids
        else:
            self._pending_evicted = []

    def _check_references(self, record: HistoryRecord) -> None:
        if self._config_id is not None and record.config_id != self._config_id():
            raise StorageValidationError(
                StorageErrorCode.FK_MISSING,
                self._path,
                f"history {record.history_id}: config_id not found in config.json",
            )
        if self._rule_ids is not None:
            known = set(self._rule_ids())
            for match in record.matched_rules:
                if match.rule_id not in known:
                    raise StorageValidationError(
                        StorageErrorCode.FK_MISSING,
                        self._path,
                        f"history {record.history_id}: rule_id {match.rule_id} "
                        "not found in safety_rules.json",
                    )


def _as_mapping(entry: JsonValue) -> Mapping[str, object]:
    if not isinstance(entry, dict):
        raise TypeError("history entry is not an object")
    return entry


def _entry_id(entry: JsonValue) -> str:
    return str(_as_mapping(entry)["history_id"])
