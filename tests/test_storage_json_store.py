"""JsonStore: atomic write, corrupt files kept, I/O and permission errors.

Covers the HA-02 DoD: atomic write, keep malformed files, malformed JSON + I/O tests.
Nothing here executes shell commands.
"""

from __future__ import annotations

import errno
import json
import os
from pathlib import Path

import pytest

from ezcli.storage import (
    JsonStore,
    JsonValue,
    SchemaViolation,
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    StorageWriteError,
)

FIXTURES = Path(__file__).parent / "fixtures" / "storage"
POSIX_USER = os.name == "posix" and hasattr(os, "geteuid") and os.geteuid() != 0


def empty_list() -> JsonValue:
    return []


def require_list(data: JsonValue) -> None:
    if not isinstance(data, list):
        raise SchemaViolation(StorageErrorCode.SHAPE, "root must be an array")


def reject_forbidden(data: JsonValue) -> None:
    if isinstance(data, list) and "forbidden" in data:
        raise SchemaViolation(StorageErrorCode.SCHEMA_INVALID, "forbidden value")


def leftovers(directory: Path) -> list[str]:
    """Names of temp files that an interrupted write could leave behind."""
    return sorted(p.name for p in directory.iterdir() if p.name.endswith(".tmp"))


# ------------------------------------------------------------------ basic I/O
def test_roundtrip_keeps_vietnamese_and_uses_lf_newline(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    store = JsonStore()
    store.write(path, [{"prompt": "Tìm tệp lớn nhất"}])
    raw = path.read_bytes()
    assert "Tìm tệp lớn nhất".encode() in raw  # no \u escapes
    assert raw.endswith(b"}\n]\n")
    assert b"\r" not in raw
    assert store.load(path, default_factory=empty_list) == [
        {"prompt": "Tìm tệp lớn nhất"}
    ]


def test_missing_file_is_initialised_from_default(tmp_path: Path) -> None:
    path = tmp_path / "new" / "dir" / "data.json"
    assert JsonStore().load(path, default_factory=empty_list) == []
    assert json.loads(path.read_text(encoding="utf-8")) == []


def test_existing_file_is_never_reinitialised(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    path.write_text('["keep"]\n', encoding="utf-8")
    loaded = JsonStore().load(path, default_factory=lambda: ["default"])
    assert loaded == ["keep"]
    assert path.read_text(encoding="utf-8") == '["keep"]\n'


def test_utf8_bom_is_accepted_on_read_and_not_written(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    path.write_bytes(b"\xef\xbb\xbf[1]")
    store = JsonStore()
    assert store.load(path, default_factory=empty_list) == [1]
    store.write(path, [2])
    assert not path.read_bytes().startswith(b"\xef\xbb\xbf")


def test_update_is_read_modify_write(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    store = JsonStore()
    store.write(path, ["a"])

    def append_b(current: JsonValue) -> JsonValue:
        assert isinstance(current, list)
        return [*current, "b"]

    assert store.update(path, append_b, default_factory=empty_list) == ["a", "b"]
    assert json.loads(path.read_text(encoding="utf-8")) == ["a", "b"]


def test_update_function_failure_leaves_file_untouched(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    store = JsonStore()
    store.write(path, ["a"])
    before = path.read_bytes()

    def boom(_current: JsonValue) -> JsonValue:
        raise SchemaViolation(StorageErrorCode.UNIQUE_VIOLATION, "duplicate name")

    with pytest.raises(StorageValidationError) as info:
        store.update(path, boom, default_factory=empty_list)
    assert info.value.code is StorageErrorCode.UNIQUE_VIOLATION
    assert path.read_bytes() == before


# -------------------------------------------------------------- atomic writes
def test_invalid_data_never_touches_the_disk(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    store = JsonStore()
    store.write(path, ["ok"])
    before = path.read_bytes()
    with pytest.raises(StorageValidationError) as info:
        store.write(path, ["forbidden"], validate=reject_forbidden)
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert path.read_bytes() == before
    assert leftovers(tmp_path) == []


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), {1, 2}, b"bytes"])
def test_unserialisable_data_is_rejected_before_writing(
    tmp_path: Path, bad: object
) -> None:
    path = tmp_path / "data.json"
    store = JsonStore()
    store.write(path, ["ok"])
    before = path.read_bytes()
    with pytest.raises(StorageValidationError):
        store.write(path, [bad])  # type: ignore[list-item]
    assert path.read_bytes() == before
    assert leftovers(tmp_path) == []


def test_failure_at_replace_keeps_old_file_and_removes_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "data.json"
    store = JsonStore()
    store.write(path, ["old"])
    before = path.read_bytes()

    def failing_replace(_src: object, _dst: object) -> None:
        raise OSError(errno.EIO, "simulated I/O error")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(StorageWriteError) as info:
        store.write(path, ["new"])
    assert info.value.code is StorageErrorCode.IO
    assert path.read_bytes() == before
    assert leftovers(tmp_path) == []


def test_disk_full_during_fsync_keeps_old_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "data.json"
    store = JsonStore()
    store.write(path, ["old"])
    before = path.read_bytes()

    def disk_full(_fd: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "fsync", disk_full)
    with pytest.raises(StorageWriteError) as info:
        store.write(path, ["new"])
    assert info.value.code is StorageErrorCode.IO
    assert path.read_bytes() == before
    assert leftovers(tmp_path) == []


def test_permission_error_on_write_is_reported_as_permission_denied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "data.json"
    store = JsonStore()
    store.write(path, ["old"])

    def denied(*_args: object, **_kwargs: object) -> None:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(os, "replace", denied)
    with pytest.raises(StorageWriteError) as info:
        store.write(path, ["new"])
    assert info.value.code is StorageErrorCode.PERMISSION_DENIED
    assert json.loads(path.read_text(encoding="utf-8")) == ["old"]


def test_parent_path_that_is_a_file_gives_io_error(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(StorageWriteError) as info:
        JsonStore().write(blocker / "data.json", [])
    assert info.value.code in {
        StorageErrorCode.IO,
        StorageErrorCode.PERMISSION_DENIED,
    }
    assert blocker.read_text(encoding="utf-8") == "x"


@pytest.mark.skipif(
    not POSIX_USER, reason="needs POSIX permissions and a non-root user"
)
def test_read_only_directory_refuses_write_and_keeps_file(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    store = JsonStore()
    store.write(path, ["old"])
    tmp_path.chmod(0o500)
    try:
        with pytest.raises(StorageWriteError) as info:
            store.write(path, ["new"])
    finally:
        tmp_path.chmod(0o700)
    assert info.value.code is StorageErrorCode.PERMISSION_DENIED
    assert json.loads(path.read_text(encoding="utf-8")) == ["old"]
    assert leftovers(tmp_path) == []


@pytest.mark.skipif(
    not POSIX_USER, reason="needs POSIX permissions and a non-root user"
)
def test_unreadable_file_reports_permission_denied(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    path.write_text("[]", encoding="utf-8")
    path.chmod(0o000)
    try:
        with pytest.raises(StorageReadError) as info:
            JsonStore().load(path, default_factory=empty_list)
    finally:
        path.chmod(0o600)
    assert info.value.code is StorageErrorCode.PERMISSION_DENIED


@pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
def test_new_files_and_directories_are_private(tmp_path: Path) -> None:
    path = tmp_path / "ezcli" / "history.json"
    JsonStore().write(path, [])
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700


# ------------------------------------------------------ corrupt files are kept
MALFORMED = [
    "config_malformed.json",
    "history_malformed.json",
    "history_empty_file.json",
]


@pytest.mark.parametrize("name", MALFORMED)
def test_malformed_fixture_is_reported_and_left_byte_identical(
    tmp_path: Path, name: str
) -> None:
    path = tmp_path / "data.json"
    original = (FIXTURES / "invalid" / name).read_bytes()
    path.write_bytes(original)
    with pytest.raises(StorageReadError) as info:
        JsonStore().load(path, default_factory=empty_list)
    assert info.value.code is StorageErrorCode.JSON_MALFORMED
    assert info.value.path == path
    assert path.read_bytes() == original  # never re-initialised, never rewritten


def test_zero_byte_file_is_malformed_not_empty_list(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    path.write_bytes(b"")
    with pytest.raises(StorageReadError) as info:
        JsonStore().load(path, default_factory=empty_list)
    assert info.value.code is StorageErrorCode.JSON_MALFORMED
    assert path.read_bytes() == b""


@pytest.mark.parametrize(
    "payload", [b"\xff\xfe\x00bad", b"[NaN]", b"[Infinity]", b"[1,]", b"{'a': 1}"]
)
def test_other_malformed_payloads(tmp_path: Path, payload: bytes) -> None:
    path = tmp_path / "data.json"
    path.write_bytes(payload)
    with pytest.raises(StorageReadError) as info:
        JsonStore().load(path, default_factory=empty_list)
    assert info.value.code is StorageErrorCode.JSON_MALFORMED
    assert path.read_bytes() == payload


def test_wrong_root_type_is_e_shape_and_file_kept(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    original = (FIXTURES / "invalid" / "history_root_not_array.json").read_bytes()
    path.write_bytes(original)
    with pytest.raises(StorageReadError) as info:
        JsonStore().load(path, default_factory=empty_list, validate=require_list)
    assert info.value.code is StorageErrorCode.SHAPE
    assert path.read_bytes() == original


def test_schema_violation_on_read_is_a_validation_error_and_file_kept(
    tmp_path: Path,
) -> None:
    path = tmp_path / "data.json"
    path.write_text('["forbidden"]', encoding="utf-8")
    with pytest.raises(StorageValidationError) as info:
        JsonStore().load(path, default_factory=empty_list, validate=reject_forbidden)
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert path.read_text(encoding="utf-8") == '["forbidden"]'


def test_writes_are_blocked_after_a_corrupt_read(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    original = b'[\n  {"history_id": "x"\n'
    path.write_bytes(original)
    store = JsonStore()
    with pytest.raises(StorageReadError):
        store.load(path, default_factory=empty_list)

    with pytest.raises(StorageWriteError) as info:
        store.write(path, ["fresh"])
    assert info.value.code is StorageErrorCode.WRITE_BLOCKED_CORRUPT
    # update() re-reads first, so it reports the real parse error again
    with pytest.raises(StorageReadError) as info2:
        store.update(path, lambda d: d, default_factory=empty_list)
    assert info2.value.code is StorageErrorCode.JSON_MALFORMED
    assert path.read_bytes() == original


def test_write_is_blocked_on_corrupt_file_with_fresh_store(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    original = b'[\n  {"history_id": "x"\n'
    path.write_bytes(original)

    with pytest.raises(StorageWriteError) as info:
        JsonStore().write(path, ["fresh"])

    assert info.value.code is StorageErrorCode.WRITE_BLOCKED_CORRUPT
    assert path.read_bytes() == original


def test_write_is_blocked_on_schema_invalid_file_with_fresh_store(
    tmp_path: Path,
) -> None:
    path = tmp_path / "data.json"
    original = b'["forbidden"]\n'
    path.write_bytes(original)

    with pytest.raises(StorageWriteError) as info:
        JsonStore().write(path, ["fresh"], validate=reject_forbidden)

    assert info.value.code is StorageErrorCode.WRITE_BLOCKED_CORRUPT
    assert path.read_bytes() == original


def test_write_revalidates_existing_file_when_validator_changes(
    tmp_path: Path,
) -> None:
    path = tmp_path / "data.json"
    original = b'["forbidden"]\n'
    path.write_bytes(original)
    store = JsonStore()

    assert store.load(path, default_factory=empty_list) == ["forbidden"]

    with pytest.raises(StorageWriteError) as info:
        store.write(path, ["fresh"], validate=reject_forbidden)

    assert info.value.code is StorageErrorCode.WRITE_BLOCKED_CORRUPT
    assert path.read_bytes() == original


def test_write_is_unblocked_once_the_user_repairs_the_file(tmp_path: Path) -> None:
    path = tmp_path / "data.json"
    path.write_bytes(b"[")
    store = JsonStore()
    with pytest.raises(StorageReadError):
        store.load(path, default_factory=empty_list)
    path.write_text("[1]", encoding="utf-8")  # user fixes it by hand
    assert store.load(path, default_factory=empty_list) == [1]
    store.write(path, [1, 2])
    assert json.loads(path.read_text(encoding="utf-8")) == [1, 2]


def test_blocking_is_per_file(tmp_path: Path) -> None:
    bad, good = tmp_path / "bad.json", tmp_path / "good.json"
    bad.write_bytes(b"[")
    store = JsonStore()
    with pytest.raises(StorageReadError):
        store.load(bad, default_factory=empty_list)
    store.write(good, ["fine"])
    assert json.loads(good.read_text(encoding="utf-8")) == ["fine"]


def test_io_read_error_does_not_block_later_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "data.json"
    path.write_text("[1]", encoding="utf-8")
    store = JsonStore()

    def broken(_self: Path) -> bytes:
        raise OSError(errno.EIO, "read failure")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", broken)
        with pytest.raises(StorageReadError) as info:
            store.load(path, default_factory=empty_list)
    assert info.value.code is StorageErrorCode.IO
    store.write(path, [2])  # transient I/O problems must not lock the file
    assert json.loads(path.read_text(encoding="utf-8")) == [2]


# ------------------------------------------------------------------- backups
def test_backup_once_copies_original_and_never_overwrites(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_text('["v1"]\n', encoding="utf-8")
    store = JsonStore()
    backup = store.backup_once(path)
    assert backup == tmp_path / "history.json.pre-migration"
    path.write_text('["v2"]\n', encoding="utf-8")
    assert store.backup_once(path) == backup
    assert backup is not None
    assert backup.read_text(encoding="utf-8") == '["v1"]\n'
    assert leftovers(tmp_path) == []


def test_backup_of_missing_file_is_none(tmp_path: Path) -> None:
    assert JsonStore().backup_once(tmp_path / "absent.json") is None
