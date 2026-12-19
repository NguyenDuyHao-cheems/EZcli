"""HistoryStore: PA03 schema (TC-08), FIFO, timestamps, migration, integrity."""

from __future__ import annotations

import contextlib
import dataclasses
import errno
import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from ezcli.domain.models import ExecutionStatus, SafetyLevel
from ezcli.storage import (
    ConfigStore,
    HistoryRecord,
    HistoryStore,
    JsonStore,
    RuleMatchRecord,
    SchemaViolation,
    StorageError,
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    StorageWriteError,
    validate_history,
)
from ezcli.storage.history_store import HISTORY_KEYS, migrate_history

FIXTURES = Path(__file__).parent / "fixtures" / "storage"


def read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def fixture_entries() -> list[dict[str, object]]:
    data = read_json(FIXTURES / "valid" / "history.json")
    assert isinstance(data, list)
    return data


def fixture_records() -> list[HistoryRecord]:
    return [HistoryRecord.from_dict(entry) for entry in fixture_entries()]


def fresh(record: HistoryRecord, *, minutes: int = 0) -> HistoryRecord:
    """Copy ``record`` with new ids (and optionally a later time)."""
    history_id = str(uuid.uuid4())
    context_id = str(uuid.uuid4())
    shift = timedelta(minutes=minutes)
    return dataclasses.replace(
        record,
        history_id=history_id,
        context_id=context_id,
        timestamp=record.timestamp + shift,
        context=dataclasses.replace(
            record.context,
            context_id=context_id,
            captured_at=record.context.captured_at + shift,
        ),
        matched_rules=tuple(
            dataclasses.replace(
                m,
                match_id=str(uuid.uuid4()),
                history_id=history_id,
                evaluated_at=m.evaluated_at + shift,
            )
            for m in record.matched_rules
        ),
    )


def nested_target(entry: dict[str, object], target: str) -> dict[str, object]:
    value: object
    if target == "context":
        value = entry["context"]
    else:
        matches = entry["matched_rules"]
        assert isinstance(matches, list)
        value = matches[0]
    assert isinstance(value, dict)
    return value


def make_store(path: Path, **kwargs: object) -> HistoryStore:
    return HistoryStore(JsonStore(), path, **kwargs)  # type: ignore[arg-type]


SAFE = fixture_records()[0]
WARNING = fixture_records()[1]
BLOCKED = fixture_records()[2]


# ------------------------------------------------------------- first run/read
def test_first_load_creates_empty_array(tmp_path: Path) -> None:
    path = tmp_path / "data" / "history.json"
    assert make_store(path).load() == []
    assert read_json(path) == []


def test_valid_fixture_loads_and_is_not_rewritten(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    original = (FIXTURES / "valid" / "history.json").read_bytes()
    path.write_bytes(original)
    records = make_store(path).load()
    assert len(records) == 7
    assert path.read_bytes() == original
    assert make_store(path).get(records[2].history_id) == records[2]
    assert make_store(path).get(str(uuid.uuid4())) is None


# ----------------------------------------------------- append and TC-08 schema
def test_append_writes_every_pa03_field_and_reloads_after_restart(
    tmp_path: Path,
) -> None:
    path = tmp_path / "history.json"
    record = fresh(WARNING)
    make_store(path).append(record)

    on_disk = read_json(path)
    assert isinstance(on_disk, list)
    assert len(on_disk) == 1
    entry = on_disk[0]
    assert set(HISTORY_KEYS) <= set(entry)
    assert entry["context"]["context_id"] == entry["context_id"]
    assert entry["matched_rules"][0]["history_id"] == entry["history_id"]
    # a brand-new process (new store objects) sees the same data
    assert make_store(path).load() == [record]


@pytest.mark.parametrize(
    "source", [BLOCKED, fixture_records()[3], fixture_records()[5]]
)
def test_commands_that_did_not_run_are_stored_with_null_results(
    tmp_path: Path, source: HistoryRecord
) -> None:
    path = tmp_path / "history.json"
    make_store(path).append(fresh(source))
    entry = read_json(path)[0]  # type: ignore[index]
    for key in ("exit_code", "stdout", "stderr", "execution_duration_ms"):
        assert entry[key] is None


def test_failed_run_keeps_exit_code_streams_and_duration(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    failed = fresh(fixture_records()[4])
    make_store(path).append(failed)
    stored = make_store(path).load()[0]
    assert stored.exit_code == 2
    assert stored.stderr is not None
    assert stored.execution_duration_ms == 15
    assert stored.explanation is None
    assert stored.context.git_branch is None


def test_entries_are_stored_oldest_first(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    store = make_store(path)
    first, second = fresh(SAFE), fresh(WARNING, minutes=5)
    store.append(first)
    store.append(second)
    assert [r.history_id for r in store.load()] == [first.history_id, second.history_id]


def test_timestamps_are_written_with_offset_and_milliseconds(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    make_store(path).append(fresh(WARNING))
    entry = read_json(path)[0]  # type: ignore[index]
    assert entry["timestamp"] == "2026-12-01T14:20:15.000+07:00"
    assert entry["context"]["captured_at"] == "2026-12-01T14:20:12.000+07:00"
    assert entry["matched_rules"][0]["evaluated_at"] == "2026-12-01T14:20:13.000+07:00"


def test_warning_without_matches_is_accepted(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    no_match = fresh(fixture_records()[6])
    assert no_match.safety_level == "warning"
    assert no_match.matched_rules == ()
    make_store(path).append(no_match)
    assert make_store(path).load() == [no_match]


# ------------------------------------------------------------ invalid appends
def timestamp_before_capture(record: HistoryRecord) -> HistoryRecord:
    return dataclasses.replace(
        record, timestamp=record.context.captured_at - timedelta(seconds=1)
    )


def timestamp_before_capture_without_matches(record: HistoryRecord) -> HistoryRecord:
    return timestamp_before_capture(dataclasses.replace(record, matched_rules=()))


def evaluated_after_timestamp(record: HistoryRecord) -> HistoryRecord:
    late = dataclasses.replace(
        record.matched_rules[0], evaluated_at=record.timestamp + timedelta(seconds=5)
    )
    return dataclasses.replace(record, matched_rules=(late,))


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: dataclasses.replace(
            r,
            status=ExecutionStatus.SUCCESS,
            exit_code=1,
            stdout="",
            stderr="",
            execution_duration_ms=1,
        ),
        lambda r: dataclasses.replace(r, safety_level=SafetyLevel.BLOCKED),
        lambda r: dataclasses.replace(r, command="ls\nrm x"),
        lambda r: dataclasses.replace(r, prompt="  "),
        lambda r: dataclasses.replace(r, timestamp=r.timestamp.replace(tzinfo=None)),
        lambda r: dataclasses.replace(
            r,
            matched_rules=(
                dataclasses.replace(r.matched_rules[0], history_id=str(uuid.uuid4())),
            ),
        ),
        lambda r: dataclasses.replace(
            r,
            matched_rules=(
                dataclasses.replace(r.matched_rules[0], matched_text="not in command"),
            ),
        ),
        timestamp_before_capture,
        timestamp_before_capture_without_matches,
        evaluated_after_timestamp,
    ],
    ids=[
        "success-with-nonzero-exit",
        "blocked-without-status-blocked",
        "multiline-command",
        "blank-prompt",
        "naive-timestamp",
        "match-history-id-mismatch",
        "matched-text-not-in-command",
        "timestamp-before-capture",
        "timestamp-before-capture-without-matches",
        "evaluated-after-timestamp",
    ],
)
def test_invalid_record_is_rejected_and_file_untouched(
    tmp_path: Path, mutate: object
) -> None:
    path = tmp_path / "history.json"
    store = make_store(path)
    store.append(fresh(SAFE))
    before = path.read_bytes()
    bad = mutate(fresh(WARNING))  # type: ignore[operator]
    with pytest.raises(StorageValidationError) as info:
        store.append(bad)
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert path.read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))
    assert not list(tmp_path.glob("*.pre-migration"))


def test_duplicate_ids_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    store = make_store(path)
    record = fresh(SAFE)
    store.append(record)
    before = path.read_bytes()
    with pytest.raises(StorageValidationError) as info:
        store.append(record)
    assert info.value.code is StorageErrorCode.DUPLICATE_PK
    assert path.read_bytes() == before


# ---------------------------------------------------------------- foreign keys
def references() -> tuple[str, set[str]]:
    config = read_json(FIXTURES / "valid" / "config.json")
    rules = read_json(FIXTURES / "valid" / "safety_rules.json")
    assert isinstance(config, dict)
    assert isinstance(rules, list)
    return str(config["config_id"]), {str(r["rule_id"]) for r in rules}


def test_foreign_keys_are_checked_on_append(tmp_path: Path) -> None:
    config_id, rule_ids = references()
    path = tmp_path / "history.json"
    store = make_store(path, config_id=lambda: config_id, rule_ids=lambda: rule_ids)
    store.append(fresh(WARNING))  # fixture ids exist in the valid config/rules
    before = path.read_bytes()

    wrong_config = dataclasses.replace(fresh(SAFE), config_id=str(uuid.uuid4()))
    with pytest.raises(StorageValidationError) as info:
        store.append(wrong_config)
    assert info.value.code is StorageErrorCode.FK_MISSING

    unknown_rule = fresh(WARNING)
    unknown_rule = dataclasses.replace(
        unknown_rule,
        matched_rules=(
            dataclasses.replace(
                unknown_rule.matched_rules[0], rule_id=str(uuid.uuid4())
            ),
        ),
    )
    with pytest.raises(StorageValidationError) as info2:
        store.append(unknown_rule)
    assert info2.value.code is StorageErrorCode.FK_MISSING
    assert path.read_bytes() == before


def test_foreign_keys_are_skipped_without_providers(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    odd = dataclasses.replace(fresh(SAFE), config_id=str(uuid.uuid4()))
    make_store(path).append(odd)
    assert make_store(path).load() == [odd]


# ------------------------------------------------------------------------ FIFO
def seeded(path: Path, count: int) -> list[HistoryRecord]:
    """Write ``count`` valid entries directly (fast path for FIFO tests)."""
    records = [fresh(SAFE, minutes=i) for i in range(count)]
    path.write_text(json.dumps([r.to_dict() for r in records]), encoding="utf-8")
    return records


def test_fifo_keeps_the_newest_1000(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    records = seeded(path, 1000)
    newest = fresh(WARNING, minutes=2000)
    make_store(path).append(newest)
    kept = make_store(path).load()
    assert len(kept) == 1000
    assert kept[0].history_id == records[1].history_id
    assert kept[-1].history_id == newest.history_id


def test_fifo_limit_comes_from_the_provider_and_is_capped_at_1000(
    tmp_path: Path,
) -> None:
    path = tmp_path / "history.json"
    store = make_store(path, max_entries=lambda: 3)
    records = [fresh(SAFE, minutes=i) for i in range(5)]
    for record in records:
        store.append(record)
    assert [r.history_id for r in store.load()] == [r.history_id for r in records[2:]]

    huge = tmp_path / "huge.json"
    seeded(huge, 1000)
    make_store(huge, max_entries=lambda: 5000).append(fresh(SAFE, minutes=3000))
    assert len(make_store(huge).load()) == 1000


def test_fifo_follows_config_max_history_entries(tmp_path: Path) -> None:
    config = ConfigStore(JsonStore(), tmp_path / "config.json")
    config.update(max_history_entries=2)
    store = make_store(
        tmp_path / "history.json",
        max_entries=lambda: config.load().max_history_entries,
    )
    for i in range(4):
        store.append(fresh(SAFE, minutes=i))
    assert len(store.load()) == 2


def test_evicted_ids_are_reported_after_the_file_is_written(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    seen: list[tuple[list[str], list[str]]] = []

    def on_evicted(ids: object) -> None:
        on_disk = read_json(path)
        assert isinstance(on_disk, list)
        seen.append((list(ids), [e["history_id"] for e in on_disk]))  # type: ignore[call-overload]

    store = make_store(path, max_entries=lambda: 2, on_evicted=on_evicted)
    records = [fresh(SAFE, minutes=i) for i in range(3)]
    for record in records:
        store.append(record)
    assert len(seen) == 1
    evicted, on_disk_ids = seen[0]
    assert evicted == [records[0].history_id]
    assert records[0].history_id not in on_disk_ids  # already trimmed (decision D11)


def test_failing_eviction_callback_does_not_fail_the_append_and_is_retried(
    tmp_path: Path,
) -> None:
    path = tmp_path / "history.json"
    calls: list[list[str]] = []
    fail = {"now": True}

    def on_evicted(ids: object) -> None:
        calls.append(list(ids))  # type: ignore[call-overload]
        if fail["now"]:
            raise StorageWriteError(StorageErrorCode.IO, None, "alias store down")

    store = make_store(path, max_entries=lambda: 1, on_evicted=on_evicted)
    first, second, third = (fresh(SAFE, minutes=i) for i in range(3))
    store.append(first)
    store.append(second)  # evicts first, callback fails
    assert store.pending_evicted == (first.history_id,)
    assert [r.history_id for r in store.load()] == [second.history_id]

    fail["now"] = False
    store.append(third)  # retries first + new eviction of second
    assert calls[-1] == [first.history_id, second.history_id]
    assert not store.pending_evicted


# ------------------------------------------------------------ corrupt files
@pytest.mark.parametrize("name", ["history_malformed.json", "history_empty_file.json"])
def test_malformed_history_is_kept_and_blocks_append(tmp_path: Path, name: str) -> None:
    path = tmp_path / "history.json"
    original = (FIXTURES / "invalid" / name).read_bytes()
    path.write_bytes(original)
    store = make_store(path)
    with pytest.raises(StorageReadError) as info:
        store.load()
    assert info.value.code is StorageErrorCode.JSON_MALFORMED
    with pytest.raises(StorageError):
        store.append(fresh(SAFE))
    assert path.read_bytes() == original
    assert not list(tmp_path.glob("*.pre-migration"))


def _history_cases() -> list[tuple[str, str]]:
    manifest = json.loads(
        (FIXTURES / "invalid" / "manifest.json").read_text(encoding="utf-8")
    )
    return [
        (name, spec["expected_code"])
        for name, spec in manifest.items()
        if spec["kind"] == "history"
    ]


def test_manifest_has_history_cases() -> None:
    assert len(_history_cases()) >= 15


@pytest.mark.parametrize(("name", "expected"), _history_cases())
def test_invalid_history_fixture_gives_its_expected_code(
    tmp_path: Path, name: str, expected: str
) -> None:
    path = tmp_path / "history.json"
    original = (FIXTURES / "invalid" / name).read_bytes()
    path.write_bytes(original)
    config_id, rule_ids = references()
    store = make_store(path, config_id=lambda: config_id, rule_ids=lambda: rule_ids)
    with pytest.raises(StorageError) as info:
        # foreign keys are a write-time/integrity check, not part of a plain read
        store.check_integrity()
    assert info.value.code.value == expected
    assert path.read_bytes() == original


def test_wrong_root_type_is_e_shape(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(StorageReadError) as info:
        make_store(path).load()
    assert info.value.code is StorageErrorCode.SHAPE


def test_failed_atomic_write_keeps_history_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    path = tmp_path / "history.json"
    store = make_store(path)
    store.append(fresh(SAFE))
    before = path.read_bytes()

    def disk_full(_fd: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "fsync", disk_full)
    with pytest.raises(StorageWriteError):
        store.append(fresh(WARNING, minutes=1))
    assert path.read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))


# ------------------------------------------------------------------- migration
LEGACY = FIXTURES / "migration" / "history_legacy_missing_optional.json"


def test_legacy_file_loads_in_memory_without_being_rewritten(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_bytes(LEGACY.read_bytes())
    record = make_store(path).load()[0]
    assert record.explanation is None
    assert record.context.git_branch is None
    assert record.matched_rules == ()
    assert path.read_bytes() == LEGACY.read_bytes()
    assert not (tmp_path / "history.json.pre-migration").exists()


def test_append_to_legacy_file_backs_up_migrates_and_keeps_unknown_fields(
    tmp_path: Path,
) -> None:
    path = tmp_path / "history.json"
    path.write_bytes(LEGACY.read_bytes())
    store = make_store(path)
    store.append(fresh(WARNING, minutes=60))

    backup = tmp_path / "history.json.pre-migration"
    assert backup.read_bytes() == LEGACY.read_bytes()
    entries = read_json(path)
    assert isinstance(entries, list)
    assert len(entries) == 2
    assert entries[0]["explanation"] is None
    assert entries[0]["matched_rules"] == []
    assert entries[0]["context"]["git_branch"] is None
    assert entries[0]["x_legacy_note"]  # unknown fields survive the rewrite

    store.append(fresh(SAFE, minutes=61))
    assert backup.read_bytes() == LEGACY.read_bytes()  # never overwritten


def test_migration_matches_the_reference_expectation() -> None:
    legacy = read_json(LEGACY)
    expected = read_json(
        FIXTURES / "migration" / "history_legacy_missing_optional.expected.json"
    )
    migrated, changed = migrate_history(legacy)  # type: ignore[arg-type]
    assert changed
    assert migrated == expected
    again, changed_again = migrate_history(migrated)
    assert again == migrated
    assert not changed_again


def test_migration_never_invents_required_fields(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    entry = fixture_entries()[0]
    del entry["prompt"]
    original = json.dumps([entry]).encode("utf-8")
    path.write_bytes(original)
    with pytest.raises(StorageValidationError) as info:
        make_store(path).load()
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert path.read_bytes() == original


def test_current_files_are_not_backed_up(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    store = make_store(path)
    store.append(fresh(SAFE))
    store.append(fresh(WARNING, minutes=1))
    assert not list(tmp_path.glob("*.pre-migration"))


# ------------------------------------------------- validator never leaks errors
WEIRD = [
    None, True, False, 0, -1, 10**30, 1.5, float("nan"), "", " ", "x", "\x00",
    "2026-12-17", "2026-13-45T99:99:99+07:00", "9999-12-31T23:59:59+99:00",
    "00000000-0000-0000-0000-000000000000", [], [1], {}, {"a": 1},
]  # fmt: skip


@pytest.mark.parametrize("key", HISTORY_KEYS)
def test_validate_history_only_raises_schema_violation(key: str) -> None:
    for weird in WEIRD:
        entry = fixture_entries()[1]
        entry[key] = weird
        with contextlib.suppress(SchemaViolation):
            validate_history([entry])


@pytest.mark.parametrize("target", ["context", "match"])
def test_nested_fields_only_raise_schema_violation(target: str) -> None:
    keys = (
        [
            "context_id",
            "working_directory",
            "current_shell",
            "os_distribution",
            "git_branch",
            "captured_at",
        ]
        if target == "context"
        else ["match_id", "history_id", "rule_id", "matched_text", "evaluated_at"]
    )
    for key in keys:
        for weird in WEIRD:
            entry = fixture_entries()[1]
            nested = nested_target(entry, target)
            nested[key] = weird
            with contextlib.suppress(SchemaViolation):
                validate_history([entry])


@pytest.mark.parametrize("root", [None, 1, "s", {}, [None], [1], ["x"], [[]]])
def test_validate_history_rejects_wrong_shapes(root: object) -> None:
    with pytest.raises(SchemaViolation):
        validate_history(root)


def test_models_round_trip_through_dict() -> None:
    for entry in fixture_entries():
        record = HistoryRecord.from_dict(entry)
        assert HistoryRecord.from_dict(record.to_dict()) == record
    match = fixture_records()[1].matched_rules[0]
    assert RuleMatchRecord.from_dict(match.to_dict()) == match


def test_timestamps_are_timezone_aware_after_load() -> None:
    for record in fixture_records():
        assert isinstance(record.timestamp, datetime)
        assert record.timestamp.tzinfo is not None
