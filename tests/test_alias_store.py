"""Tests for HANH-03 alias persistence."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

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
)


def timestamp(value: str = "2026-12-20T10:00:00+07:00") -> datetime:
    return datetime.fromisoformat(value)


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
    fixture = (Path(__file__).parent / "fixtures" / "aliases_valid.json").read_text(
        encoding="utf-8"
    )
    path.write_text(fixture, encoding="utf-8")

    aliases = AliasStore(path).load()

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


def test_duplicate_alias_name_is_rejected(tmp_path: Path) -> None:
    store = AliasStore(tmp_path / "aliases.json")
    store.save([make_alias()])
    duplicate = make_alias(alias_id="4e6f8ca2-3d5f-4b7c-9e1f-468ace135790")

    with pytest.raises(StorageValidationError) as info:
        store.save([make_alias(), duplicate])

    assert info.value.code is StorageErrorCode.UNIQUE_VIOLATION


def test_clear_source_history_clears_only_matching_aliases(tmp_path: Path) -> None:
    store = AliasStore(tmp_path / "aliases.json")
    history_id = "a3f1c8e2-4b7d-4e1a-9f32-112233445566"
    matching = make_alias(source_history_id=history_id)
    untouched = make_alias(
        name="findlog",
        alias_id="5f7a9db3-4e6a-4c8d-af20-579bdf246801",
    )
    store.save([matching, untouched])

    assert store.clear_source_history(history_id) == 1
    aliases = store.load()
    assert aliases[0].source_history_id is None
    assert aliases[1].source_history_id is None
