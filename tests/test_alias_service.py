"""Tests for UC03 alias business operations."""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import ezcli.safety.aliases as aliases_module
from ezcli.domain.models import CommandAlias
from ezcli.safety import (
    AliasAlreadyExistsError,
    AliasConfirmationStaleError,
    AliasNotFoundError,
    AliasService,
    AliasStore,
    AliasValidationError,
    validate_bash_syntax,
)
from ezcli.storage import StorageErrorCode, StorageValidationError


def service_for(
    path: Path,
    *,
    syntax_checker: Callable[[str], None] = lambda _command: None,
) -> AliasService:
    return AliasService(
        AliasStore(path, is_system_command=lambda _name: False),
        syntax_checker=syntax_checker,
    )


def test_create_alias_validates_syntax_and_persists(tmp_path: Path) -> None:
    checked: list[str] = []
    service = service_for(
        tmp_path / "aliases.json",
        syntax_checker=lambda command: checked.append(command),
    )

    created = service.create_alias(
        "findpy",
        "find . -name '*.py'",
        "Find Python files",
    )

    assert checked == ["find . -name '*.py'"]
    assert service.get_alias("findpy") == created
    assert service.list_aliases() == [created]
    assert created.alias_id
    assert created.created_at == created.updated_at


def test_duplicate_create_without_confirmation_does_not_write(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    service = service_for(path)
    original = service.create_alias("findpy", "find . -name '*.py'")
    before = path.read_bytes()

    with pytest.raises(AliasAlreadyExistsError) as info:
        service.create_alias("findpy", "find . -name '*.txt'")

    assert info.value.alias_name == "findpy"
    assert path.read_bytes() == before
    assert service.get_alias("findpy") == original


def test_invalid_bash_command_is_not_persisted(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"

    def reject_command(_command: str) -> None:
        raise AliasValidationError("INVALID_ALIAS_COMMAND")

    service = service_for(path, syntax_checker=reject_command)

    with pytest.raises(AliasValidationError) as info:
        service.create_alias("findpy", "if then")

    assert info.value.code == "INVALID_ALIAS_COMMAND"
    assert not path.exists()


def test_invalid_bash_update_does_not_change_existing_alias(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "aliases.json"
    original = service_for(path).create_alias("findpy", "find . -name '*.py'")
    service = service_for(path, syntax_checker=validate_bash_syntax)
    before = path.read_bytes()
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=2,
            stderr="bash: syntax error",
        ),
    )

    with pytest.raises(AliasValidationError) as info:
        service.update_alias(original.alias_id, command="if then")

    assert info.value.code == "INVALID_ALIAS_COMMAND"
    assert path.read_bytes() == before
    unchanged = service.get_alias("findpy")
    assert unchanged is not None
    assert unchanged.command == "find . -name '*.py'"


def test_confirmed_create_overwrite_keeps_identity_and_creation_time(
    tmp_path: Path,
) -> None:
    service = service_for(tmp_path / "aliases.json")
    original = service.create_alias("findpy", "find . -name '*.py'")

    with pytest.raises(AliasAlreadyExistsError) as info:
        service.create_alias("findpy", "find . -name '*.txt'")

    updated = service.create_alias(
        "findpy",
        "find . -name '*.txt'",
        "Find text files",
        overwrite=True,
        confirmation=info.value.confirmation,
    )

    assert updated.alias_id == original.alias_id
    assert updated.created_at == original.created_at
    assert updated.command == "find . -name '*.txt'"
    assert updated.description == "Find text files"
    assert updated.updated_at > original.updated_at
    assert service.list_aliases() == [updated]


def test_confirmed_overwrite_timestamp_advances_from_locked_record(
    tmp_path: Path,
) -> None:
    future = datetime.fromisoformat("2030-01-01T00:00:00+00:00")
    store = AliasStore(
        tmp_path / "aliases.json",
        is_system_command=lambda _name: False,
    )
    existing = CommandAlias(
        alias_id="3d5f7b91-2c4e-4a6b-8d0f-3579bdf12468",
        alias_name="findpy",
        command="find . -name '*.py'",
        description=None,
        source_history_id=None,
        created_at=future,
        updated_at=future,
    )
    store.save([existing])
    service = AliasService(store, syntax_checker=lambda _command: None)

    with pytest.raises(AliasAlreadyExistsError) as info:
        service.create_alias("findpy", "find . -name '*.txt'")

    updated = service.create_alias(
        "findpy",
        "find . -name '*.txt'",
        overwrite=True,
        confirmation=info.value.confirmation,
    )

    assert updated.alias_id == existing.alias_id
    assert updated.created_at == existing.created_at
    assert updated.updated_at > existing.updated_at
    assert service.get_alias("findpy") == updated


def test_stale_create_confirmation_cannot_overwrite_recreated_alias(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    first_session = service_for(path)
    second_session = service_for(path)
    original = first_session.create_alias("findpy", "find . -name '*.py'")

    with pytest.raises(AliasAlreadyExistsError) as info:
        first_session.create_alias("findpy", "find . -name '*.txt'")

    second_session.delete_alias(original.alias_id)
    replacement = second_session.create_alias("findpy", "find . -name '*.log'")
    before = path.read_bytes()

    with pytest.raises(AliasConfirmationStaleError):
        first_session.create_alias(
            "findpy",
            "find . -name '*.txt'",
            overwrite=True,
            confirmation=info.value.confirmation,
        )

    assert path.read_bytes() == before
    assert first_session.get_alias("findpy") == replacement


def test_stale_create_confirmation_rejects_modified_same_alias(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    first_session = service_for(path)
    second_session = service_for(path)
    original = first_session.create_alias("findpy", "find . -name '*.py'")

    with pytest.raises(AliasAlreadyExistsError) as info:
        first_session.create_alias("findpy", "find . -name '*.txt'")

    changed = second_session.update_alias(
        original.alias_id,
        command="find . -name '*.log'",
    )
    before = path.read_bytes()

    with pytest.raises(AliasConfirmationStaleError):
        first_session.create_alias(
            "findpy",
            "find . -name '*.txt'",
            overwrite=True,
            confirmation=info.value.confirmation,
        )

    assert path.read_bytes() == before
    assert first_session.get_alias("findpy") == changed


def test_stale_create_confirmation_rejects_upsert_with_unchanged_timestamp(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    store = AliasStore(path, is_system_command=lambda _name: False)
    service = AliasService(store, syntax_checker=lambda _command: None)
    original = service.create_alias("findpy", "find . -name '*.py'")

    with pytest.raises(AliasAlreadyExistsError) as info:
        service.create_alias("findpy", "find . -name '*.txt'")

    changed = replace(original, command="find . -name '*.log'")
    store.upsert(changed)
    before = path.read_bytes()

    with pytest.raises(AliasConfirmationStaleError):
        service.create_alias(
            "findpy",
            "find . -name '*.txt'",
            overwrite=True,
            confirmation=info.value.confirmation,
        )

    assert path.read_bytes() == before
    assert service.get_alias("findpy") == changed


@pytest.mark.parametrize(
    ("rename", "changed_index"),
    [(False, 0), (True, 0), (True, 1)],
    ids=["overwrite-target", "rename-target", "rename-source"],
)
def test_confirmation_detects_changed_dangling_history_reference(
    tmp_path: Path, rename: bool, changed_index: int
) -> None:
    path = tmp_path / "aliases.json"
    history_path = tmp_path / "history.json"
    service = AliasService(
        AliasStore(path, history_path=history_path, is_system_command=lambda _: False),
        syntax_checker=lambda _command: None,
    )
    service.create_alias("findpy", "pwd")
    source = service.create_alias("findtxt", "ls") if rename else None

    def overwrite(confirmation: aliases_module.AliasConfirmation | None) -> None:
        if source is None:
            service.create_alias(
                "findpy",
                "ls",
                overwrite=confirmation is not None,
                confirmation=confirmation,
            )
        else:
            service.update_alias(
                source.alias_id,
                alias_name="findpy",
                overwrite=confirmation is not None,
                confirmation=confirmation,
            )

    with pytest.raises(AliasAlreadyExistsError) as collision:
        overwrite(None)

    # A linked history entry was added by another writer and then disappeared.
    data = json.loads(path.read_text(encoding="utf-8"))
    data[changed_index]["source_history_id"] = "a3f1c8e2-4b7d-4e1a-9f32-112233445566"
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()

    with pytest.raises(AliasConfirmationStaleError):
        overwrite(collision.value.confirmation)
    assert path.read_bytes() == before

    with pytest.raises(AliasAlreadyExistsError) as refreshed:
        overwrite(None)
    overwrite(refreshed.value.confirmation)
    saved = service.get_alias("findpy")
    assert saved is not None
    assert saved.command == "ls"
    assert saved.source_history_id is None


def test_update_existing_alias_when_name_is_now_a_runtime_command(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    initial_store = AliasStore(path, is_system_command=lambda _name: False)
    initial_service = AliasService(initial_store, syntax_checker=lambda _command: None)
    original = initial_service.create_alias("findpy", "find . -name '*.py'")

    store = AliasStore(path, is_system_command=lambda name: name == "findpy")
    service = AliasService(store, syntax_checker=lambda _command: None)

    updated = service.update_alias(
        original.alias_id,
        command="find . -name '*.log'",
    )

    assert updated.alias_name == "findpy"
    assert updated.command == "find . -name '*.log'"


def test_stale_confirmation_does_not_create_missing_alias_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    service = service_for(path)
    service.create_alias("findpy", "find . -name '*.py'")

    with pytest.raises(AliasAlreadyExistsError) as info:
        service.create_alias("findpy", "find . -name '*.txt'")

    path.unlink()
    with pytest.raises(AliasConfirmationStaleError):
        service.create_alias(
            "findpy",
            "find . -name '*.txt'",
            overwrite=True,
            confirmation=info.value.confirmation,
        )

    assert not path.exists()


def test_invalid_history_reference_does_not_create_missing_alias_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    store = AliasStore(
        path,
        history_path=tmp_path / "history.json",
        is_system_command=lambda _name: False,
    )
    service = AliasService(store, syntax_checker=lambda _command: None)

    with pytest.raises(StorageValidationError) as info:
        service.create_alias(
            "findpy",
            "find . -name '*.py'",
            source_history_id="b4a2d9f3-5c8e-4f2b-8a43-223344556677",
        )

    assert info.value.code is StorageErrorCode.FK_MISSING
    assert not path.exists()


def test_create_overwrite_requires_a_confirmation_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"
    service = service_for(path)
    original = service.create_alias("findpy", "find . -name '*.py'")
    before = path.read_bytes()

    with pytest.raises(AliasConfirmationStaleError):
        service.create_alias(
            "findpy",
            "find . -name '*.txt'",
            overwrite=True,
        )

    assert path.read_bytes() == before
    assert service.get_alias("findpy") == original


def test_update_by_id_requires_confirmation_for_name_collision(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    service = service_for(path)
    first = service.create_alias("findpy", "find . -name '*.py'")
    conflicting = service.create_alias("findtxt", "find . -name '*.txt'")
    before = path.read_bytes()

    with pytest.raises(AliasAlreadyExistsError) as info:
        service.update_alias(first.alias_id, alias_name="findtxt")

    assert path.read_bytes() == before

    updated = service.update_alias(
        first.alias_id,
        alias_name="findtxt",
        overwrite=True,
        confirmation=info.value.confirmation,
    )

    assert updated.alias_id == first.alias_id
    assert updated.created_at == first.created_at
    assert service.list_aliases() == [updated]
    assert service.get_alias("findtxt") == updated
    assert conflicting.alias_id != updated.alias_id


def test_stale_rename_confirmation_cannot_remove_recreated_alias(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    first_session = service_for(path)
    second_session = service_for(path)
    source = first_session.create_alias("findpy", "find . -name '*.py'")
    conflict = first_session.create_alias("findtxt", "find . -name '*.txt'")

    with pytest.raises(AliasAlreadyExistsError) as info:
        first_session.update_alias(source.alias_id, alias_name="findtxt")

    second_session.delete_alias(conflict.alias_id)
    replacement = second_session.create_alias("findtxt", "find . -name '*.log'")
    before = path.read_bytes()

    with pytest.raises(AliasConfirmationStaleError):
        first_session.update_alias(
            source.alias_id,
            alias_name="findtxt",
            overwrite=True,
            confirmation=info.value.confirmation,
        )

    assert path.read_bytes() == before
    assert first_session.get_alias("findpy") == source
    assert first_session.get_alias("findtxt") == replacement


def test_stale_rename_confirmation_rejects_modified_source(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    first_session = service_for(path)
    second_session = service_for(path)
    source = first_session.create_alias("findpy", "find . -name '*.py'")
    target = first_session.create_alias("findtxt", "find . -name '*.txt'")

    with pytest.raises(AliasAlreadyExistsError) as info:
        first_session.update_alias(source.alias_id, alias_name="findtxt")

    changed_source = second_session.update_alias(
        source.alias_id,
        command="find . -name '*.log'",
    )
    before = path.read_bytes()

    with pytest.raises(AliasConfirmationStaleError):
        first_session.update_alias(
            source.alias_id,
            alias_name="findtxt",
            overwrite=True,
            confirmation=info.value.confirmation,
        )

    assert path.read_bytes() == before
    assert first_session.get_alias("findpy") == changed_source
    assert first_session.get_alias("findtxt") == target


def test_update_and_delete_missing_alias_raise(tmp_path: Path) -> None:
    service = service_for(tmp_path / "aliases.json")
    missing_id = "3d5f7b91-2c4e-4a6b-8d0f-3579bdf12468"

    with pytest.raises(AliasNotFoundError):
        service.update_alias(missing_id, command="echo updated")

    with pytest.raises(AliasNotFoundError):
        service.delete_alias(missing_id)


def test_update_can_clear_description_and_delete_by_id(tmp_path: Path) -> None:
    service = service_for(tmp_path / "aliases.json")
    original = service.create_alias(
        "findpy",
        "find . -name '*.py'",
        "Find Python files",
    )

    updated = service.update_alias(
        original.alias_id,
        command="find . -name '*.py' -type f",
        description=None,
    )

    assert updated.alias_id == original.alias_id
    assert updated.created_at == original.created_at
    assert updated.command == "find . -name '*.py' -type f"
    assert updated.description is None

    service.delete_alias(updated.alias_id)

    assert service.list_aliases() == []


def test_bash_validation_uses_syntax_only_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_run(
        args: list[str],
        *,
        check: bool,
        capture_output: bool,
        text: bool,
        timeout: int,
        env: dict[str, str],
    ) -> SimpleNamespace:
        captured.update(
            args=args,
            check=check,
            capture_output=capture_output,
            text=text,
            timeout=timeout,
            env=env,
        )
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    validate_bash_syntax("echo ok; touch /tmp/not-created")

    assert captured == {
        "args": ["bash", "-n", "-c", "echo ok; touch /tmp/not-created"],
        "check": False,
        "capture_output": True,
        "text": True,
        "timeout": 5,
        "env": {"PATH": os.defpath},
    }


def test_bash_builtin_probe_does_not_inherit_bash_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_run(*_args: object, **kwargs: object) -> SimpleNamespace:
        captured.update(kwargs)
        return SimpleNamespace(returncode=0, stderr="", stdout="printf\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    aliases_module._bash_command_names.cache_clear()
    try:
        assert aliases_module._bash_command_names() == frozenset({"printf"})
    finally:
        aliases_module._bash_command_names.cache_clear()

    env = captured["env"]
    assert isinstance(env, dict)
    assert env == {"PATH": os.defpath}
    assert "BASH_ENV" not in env


def test_invalid_bash_syntax_raises_validation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=2,
            stderr="bash: syntax error",
        ),
    )

    with pytest.raises(AliasValidationError) as info:
        validate_bash_syntax("if then")

    assert info.value.code == "INVALID_ALIAS_COMMAND"
    assert "syntax error" in str(info.value)


def test_bash_validation_rejects_nul_as_alias_validation_error() -> None:
    with pytest.raises(AliasValidationError) as info:
        validate_bash_syntax("echo \x00")

    assert info.value.code == "INVALID_ALIAS_COMMAND"


def test_nul_command_does_not_change_existing_alias(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"
    service = service_for(path, syntax_checker=validate_bash_syntax)
    original = service.create_alias("findpy", "find . -name '*.py'")
    before = path.read_bytes()

    with pytest.raises(AliasValidationError) as info:
        service.update_alias(original.alias_id, command="echo \x00")

    assert info.value.code == "INVALID_ALIAS_COMMAND"
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    ("failure", "expected_code"),
    [
        (PermissionError("permission denied"), "BASH_VALIDATION_FAILED"),
        (ValueError("embedded null byte"), "INVALID_ALIAS_COMMAND"),
    ],
)
def test_bash_launch_errors_are_normalized(
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception,
    expected_code: str,
) -> None:
    def fail_run(*_args: object, **_kwargs: object) -> None:
        raise failure

    monkeypatch.setattr(subprocess, "run", fail_run)

    with pytest.raises(AliasValidationError) as info:
        validate_bash_syntax("echo ok")

    assert info.value.code == expected_code


@pytest.mark.parametrize(
    ("failure", "expected_code"),
    [
        (FileNotFoundError(), "BASH_UNAVAILABLE"),
        (subprocess.TimeoutExpired(cmd="bash", timeout=5), "BASH_VALIDATION_TIMEOUT"),
        (PermissionError("permission denied"), "BASH_VALIDATION_FAILED"),
    ],
)
def test_bash_validation_failure_does_not_update_existing_alias(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception,
    expected_code: str,
) -> None:
    path = tmp_path / "aliases.json"
    original = service_for(path).create_alias("findpy", "find . -name '*.py'")
    service = service_for(path, syntax_checker=validate_bash_syntax)
    before = path.read_bytes()

    def fail_run(*_args: object, **_kwargs: object) -> None:
        raise failure

    monkeypatch.setattr(subprocess, "run", fail_run)

    with pytest.raises(AliasValidationError) as info:
        service.update_alias(original.alias_id, command="echo updated")

    assert info.value.code == expected_code
    assert path.read_bytes() == before
    unchanged = service.get_alias("findpy")
    assert unchanged is not None
    assert unchanged.command == "find . -name '*.py'"


def test_update_alias_rejects_stale_expected_source_under_lock(tmp_path: Path) -> None:
    path = tmp_path / "aliases.json"
    service = service_for(path)
    original = service.create_alias("alpha", "echo a1")
    external = service.update_alias(original.alias_id, command="echo a2")

    with pytest.raises(AliasConfirmationStaleError):
        service.update_alias(
            original.alias_id,
            alias_name="beta",
            command="echo stale",
            expected_source=original,
        )

    unchanged = service.get_alias("alpha")
    assert unchanged == external
    assert service.get_alias("beta") is None

    updated = service.update_alias(
        original.alias_id,
        alias_name="beta",
        command="echo confirmed",
        expected_source=external,
    )
    assert updated.alias_name == "beta"
    assert updated.command == "echo confirmed"


def test_delete_alias_rejects_stale_expected_snapshot_under_lock(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    service = service_for(path)
    original = service.create_alias("alpha", "echo original")
    external = service.update_alias(original.alias_id, command="echo updated")

    with pytest.raises(AliasConfirmationStaleError):
        service.delete_alias(original.alias_id, expected_snapshot=original)

    still_present = service.get_alias("alpha")
    assert still_present == external

    service.delete_alias(original.alias_id, expected_snapshot=external)
    assert service.list_aliases() == []
