"""Tests for HANH-03 alias persistence."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

import pytest

import ezcli.safety.aliases as aliases_module
from ezcli.domain.models import CommandAlias
from ezcli.safety.aliases import (
    AliasStore,
    AliasValidationError,
    validate_alias_name,
)
from ezcli.storage import (
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    StorageWriteError,
)

VALID_HISTORY_FIXTURE = (
    Path(__file__).parent / "fixtures" / "storage" / "valid" / "history.json"
)


def timestamp(value: str = "2026-12-20T10:00:00+07:00") -> datetime:
    return datetime.fromisoformat(value)


@pytest.fixture(autouse=True)
def isolate_history_data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("EZCLI_DATA_DIR", str(tmp_path / "data"))


def write_valid_history(path: Path) -> None:
    path.write_bytes(VALID_HISTORY_FIXTURE.read_bytes())


def make_alias(
    *,
    name: str = "findpy",
    alias_id: str = "3d5f7b91-2c4e-4a6b-8d0f-3579bdf12468",
    source_history_id: str | None = None,
) -> CommandAlias:
    return CommandAlias(
        alias_id=alias_id,
        alias_name=name,
        command='find . -name "*.py" -type f',
        description="Tìm tệp Python",
        source_history_id=source_history_id,
        created_at=timestamp(),
        updated_at=timestamp(),
    )


def test_missing_alias_file_is_initialised_as_empty_list(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"
    store = AliasStore(path)

    assert store.load() == []
    assert json.loads(path.read_text(encoding="utf-8")) == []


def test_alias_fixture_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"
    history_path = tmp_path / "history.json"
    write_valid_history(history_path)
    fixture = (Path(__file__).parent / "fixtures" / "aliases_valid.json").read_text(
        encoding="utf-8"
    )
    path.write_text(fixture, encoding="utf-8")

    aliases = AliasStore(path, history_path=history_path).load()

    assert [alias.alias_name for alias in aliases] == ["find-big-logs", "findpy"]
    assert aliases[0].created_at.tzinfo is not None


def test_malformed_alias_file_is_preserved_and_read_error_is_raised(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    malformed = (
        Path(__file__).parent / "fixtures" / "aliases_malformed.json"
    ).read_bytes()
    path.write_bytes(malformed)
    before = path.read_bytes()

    with pytest.raises(StorageReadError) as info:
        AliasStore(path).load()

    assert info.value.code is StorageErrorCode.JSON_MALFORMED
    assert path.read_bytes() == before


def test_save_preserves_malformed_alias_file(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"
    malformed = b"["
    path.write_bytes(malformed)

    with pytest.raises(StorageWriteError) as info:
        AliasStore(path).save([make_alias()])

    assert info.value.code is StorageErrorCode.WRITE_BLOCKED_CORRUPT
    assert path.read_bytes() == malformed


def test_schema_invalid_alias_file_is_preserved(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"
    invalid = b'[{"alias_id": "not-a-uuid"}]\n'
    path.write_bytes(invalid)

    with pytest.raises(StorageValidationError) as info:
        AliasStore(path).load()

    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert path.read_bytes() == invalid


def test_load_and_mutate_other_alias_when_name_is_now_a_runtime_command(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    legacy = make_alias(name="printf")
    other = make_alias(
        name="findlog",
        alias_id="5f7a9db3-4e6a-4c8d-af20-579bdf246801",
    )
    path.write_text(
        json.dumps(
            [aliases_module.alias_to_dict(legacy), aliases_module.alias_to_dict(other)]
        ),
        encoding="utf-8",
    )
    store = AliasStore(path, is_system_command=lambda name: name == "printf")

    assert store.load() == [legacy, other]
    assert store.delete("findlog")
    assert store.load() == [legacy]


@pytest.mark.parametrize(
    ("name", "command", "expected"),
    [
        ("", None, "EMPTY_ALIAS_NAME"),
        ("   ", None, "EMPTY_ALIAS_NAME"),
        ("bad name", None, "INVALID_ALIAS_NAME"),
        ("findpy!", None, "INVALID_ALIAS_NAME"),
        ("rm", None, "RESERVED_COMMAND_NAME"),
        ("findpy", "   ", "EMPTY_ALIAS_COMMAND"),
    ],
)
def test_alias_validation_codes(
    name: str,
    command: str | None,
    expected: str,
) -> None:
    with pytest.raises(AliasValidationError) as info:
        validate_alias_name(name, command)
    assert info.value.code == expected


def test_upsert_insert_replace_and_delete(tmp_path: Path) -> None:
    store = AliasStore(tmp_path / "aliases.json")
    first = make_alias()
    store.upsert(first)

    assert store.get_by_name("findpy") == first

    replacement = make_alias(
        name="findpy",
        alias_id=first.alias_id,
    )
    replacement = CommandAlias(
        alias_id=replacement.alias_id,
        alias_name=replacement.alias_name,
        command="find . -name '*.txt'",
        description="Tìm tệp text",
        source_history_id=replacement.source_history_id,
        created_at=replacement.created_at,
        updated_at=timestamp("2026-12-20T11:00:00+07:00"),
    )
    store.upsert(replacement)

    assert store.get_by_name("findpy") == replacement
    assert store.delete("findpy") is True
    assert store.delete("findpy") is False
    assert store.load() == []


@pytest.mark.parametrize(
    "source_history_id", [None, "a3f1c8e2-4b7d-4e1a-9f32-112233445566"]
)
def test_insert_if_absent_duplicate_does_not_write(
    tmp_path: Path, source_history_id: str | None
) -> None:
    store = AliasStore(
        tmp_path / "aliases.json", history_path=tmp_path / "history.json"
    )
    original = make_alias()
    store.save([original])
    before = store.path.read_bytes()

    duplicate = make_alias(
        alias_id="4e6f8ca2-3d5f-4b7c-9e1f-468ace135790",
        source_history_id=source_history_id,
    )

    assert store.insert_if_absent(duplicate) is False
    assert store.path.read_bytes() == before


def test_duplicate_alias_name_is_rejected(tmp_path: Path) -> None:
    store = AliasStore(tmp_path / "aliases.json")
    store.save([make_alias()])
    original = store.path.read_bytes()
    duplicate = make_alias(alias_id="4e6f8ca2-3d5f-4b7c-9e1f-468ace135790")

    with pytest.raises(StorageValidationError) as info:
        store.save([make_alias(), duplicate])

    assert info.value.code is StorageErrorCode.UNIQUE_VIOLATION
    assert store.path.read_bytes() == original


def test_alias_store_rejects_reserved_names(tmp_path: Path) -> None:
    store = AliasStore(
        tmp_path / "aliases.json",
        is_system_command=lambda name: name == "custom-command",
    )

    for name in ("rm", "custom-command"):
        with pytest.raises(StorageValidationError) as info:
            store.save([make_alias(name=name)])
        assert info.value.code is StorageErrorCode.SCHEMA_INVALID


def test_alias_name_rejects_runtime_bash_builtin() -> None:
    with pytest.raises(AliasValidationError) as info:
        validate_alias_name("printf")

    assert info.value.code == "RESERVED_COMMAND_NAME"


def test_alias_name_rejects_runtime_path_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name: "/usr/bin/runtime-tool" if name == "runtime-tool" else None,
    )
    monkeypatch.setattr(aliases_module, "_bash_command_names", lambda: frozenset())

    with pytest.raises(AliasValidationError) as info:
        validate_alias_name("runtime-tool")

    assert info.value.code == "RESERVED_COMMAND_NAME"


def test_save_rejects_source_history_id_missing_from_history(
    tmp_path: Path,
) -> None:
    history_path = tmp_path / "history.json"
    history_path.write_text("[]", encoding="utf-8")
    store = AliasStore(tmp_path / "aliases.json", history_path=history_path)

    with pytest.raises(StorageValidationError) as info:
        store.save(
            [make_alias(source_history_id="b4a2d9f3-5c8e-4f2b-8a43-223344556677")]
        )

    assert info.value.code is StorageErrorCode.FK_MISSING
    assert not store.path.exists()


def test_load_repairs_dangling_source_history_reference(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"
    history_path = tmp_path / "history.json"
    write_valid_history(history_path)
    store = AliasStore(path, history_path=history_path)
    source_id = "a3f1c8e2-4b7d-4e1a-9f32-112233445566"
    store.save([make_alias(source_history_id=source_id)])

    history_path.write_text("[]", encoding="utf-8")

    aliases = store.load()

    assert aliases[0].source_history_id is None
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved[0]["source_history_id"] is None


def test_load_preserves_aliases_when_history_is_malformed(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"
    history_path = tmp_path / "history.json"
    write_valid_history(history_path)
    store = AliasStore(path, history_path=history_path)
    store.save([make_alias(source_history_id="a3f1c8e2-4b7d-4e1a-9f32-112233445566")])
    aliases_before = path.read_bytes()
    history_path.write_bytes(b"[")

    with pytest.raises(StorageReadError) as info:
        store.load()

    assert info.value.code is StorageErrorCode.JSON_MALFORMED
    assert path.read_bytes() == aliases_before


def test_clear_source_history_clears_only_matching_aliases(tmp_path: Path) -> None:
    history_path = tmp_path / "history.json"
    write_valid_history(history_path)
    store = AliasStore(tmp_path / "aliases.json", history_path=history_path)
    history_id = "a3f1c8e2-4b7d-4e1a-9f32-112233445566"
    matching = make_alias(source_history_id=history_id)
    untouched = make_alias(
        name="findlog",
        alias_id="5f7a9db3-4e6a-4c8d-af20-579bdf246801",
    )
    store.save([matching, untouched])

    history_path.write_text("[]", encoding="utf-8")

    assert store.clear_source_history(history_id) == 1
    aliases = store.load()
    assert aliases[0].source_history_id is None
    assert aliases[1].source_history_id is None


def test_invalid_alias_does_not_create_history(tmp_path: Path) -> None:
    history_path = tmp_path / "missing" / "history.json"
    store = AliasStore(tmp_path / "aliases.json", history_path=history_path)
    invalid = make_alias(
        name="bad name", source_history_id="a3f1c8e2-4b7d-4e1a-9f32-112233445566"
    )

    with pytest.raises(StorageValidationError) as info:
        store.save([invalid])

    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert list(tmp_path.iterdir()) == []


def test_alias_repair_keeps_concurrent_insert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "aliases.json"
    history_path = tmp_path / "history.json"
    write_valid_history(history_path)
    reader = AliasStore(path, history_path=history_path)
    writer = AliasStore(path, history_path=history_path)
    old = make_alias(source_history_id="a3f1c8e2-4b7d-4e1a-9f32-112233445566")
    new = make_alias(name="findtxt", alias_id="432664c7-3a5b-4d9a-a320-05a55d46ade8")
    reader.save([old])

    def history_ids() -> set[str]:
        writer.save([old, new])
        history_path.write_text("[]", encoding="utf-8")
        return set()

    with monkeypatch.context() as patch:
        patch.setattr(reader, "_history_ids", history_ids)
        assert reader.load() == [make_alias(), new]
    assert writer.load() == [make_alias(), new]
