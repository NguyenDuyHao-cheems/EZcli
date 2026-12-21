"""Tests for UC03 alias business operations."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from ezcli.safety import (
    AliasAlreadyExistsError,
    AliasNotFoundError,
    AliasService,
    AliasStore,
    AliasValidationError,
    validate_bash_syntax,
)


def service_for(
    path: Path,
    *,
    syntax_checker: Callable[[str], None] = lambda _command: None,
) -> AliasService:
    return AliasService(AliasStore(path), syntax_checker=syntax_checker)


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
    service = AliasService(AliasStore(path))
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

    updated = service.create_alias(
        "findpy",
        "find . -name '*.txt'",
        "Find text files",
        overwrite=True,
    )

    assert updated.alias_id == original.alias_id
    assert updated.created_at == original.created_at
    assert updated.command == "find . -name '*.txt'"
    assert updated.description == "Find text files"
    assert updated.updated_at >= original.updated_at
    assert service.list_aliases() == [updated]


def test_update_by_id_requires_confirmation_for_name_collision(
    tmp_path: Path,
) -> None:
    path = tmp_path / "aliases.json"
    service = service_for(path)
    first = service.create_alias("findpy", "find . -name '*.py'")
    conflicting = service.create_alias("findtxt", "find . -name '*.txt'")
    before = path.read_bytes()

    with pytest.raises(AliasAlreadyExistsError):
        service.update_alias(first.alias_id, alias_name="findtxt")

    assert path.read_bytes() == before

    updated = service.update_alias(
        first.alias_id,
        alias_name="findtxt",
        overwrite=True,
    )

    assert updated.alias_id == first.alias_id
    assert updated.created_at == first.created_at
    assert service.list_aliases() == [updated]
    assert service.get_alias("findtxt") == updated
    assert conflicting.alias_id != updated.alias_id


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
    ) -> SimpleNamespace:
        captured.update(
            args=args,
            check=check,
            capture_output=capture_output,
            text=text,
            timeout=timeout,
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
    }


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


@pytest.mark.parametrize(
    ("failure", "expected_code"),
    [
        (FileNotFoundError(), "BASH_UNAVAILABLE"),
        (subprocess.TimeoutExpired(cmd="bash", timeout=5), "BASH_VALIDATION_TIMEOUT"),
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
    service = AliasService(AliasStore(path))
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
