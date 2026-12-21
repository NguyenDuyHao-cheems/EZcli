"""Business operations for creating and managing command aliases."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from enum import Enum
from uuid import uuid4

from ezcli.domain.models import CommandAlias
from ezcli.safety.aliases import (
    AliasAlreadyExistsError,
    AliasNotFoundError,
    AliasStore,
    AliasValidationError,
)


class _Unset(Enum):
    VALUE = "unset"


_UNSET = _Unset.VALUE


def validate_bash_syntax(command: str) -> None:
    """Check Bash syntax without executing the command."""
    try:
        result = subprocess.run(
            ["bash", "-n", "-c", command],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except FileNotFoundError as exc:
        raise AliasValidationError("BASH_UNAVAILABLE") from exc
    except subprocess.TimeoutExpired as exc:
        raise AliasValidationError("BASH_VALIDATION_TIMEOUT") from exc

    if result.returncode != 0:
        raise AliasValidationError(
            "INVALID_ALIAS_COMMAND",
            result.stderr.strip() or None,
        )


class AliasService:
    """Apply UC03 business rules on top of ``AliasStore``."""

    def __init__(
        self,
        store: AliasStore | None = None,
        *,
        syntax_checker: Callable[[str], None] = validate_bash_syntax,
    ) -> None:
        self._store = store if store is not None else AliasStore()
        self._syntax_checker = syntax_checker

    def list_aliases(self) -> list[CommandAlias]:
        return self._store.load()

    def get_alias(self, alias_name: str) -> CommandAlias | None:
        return self._store.get_by_name(alias_name)

    def validate_alias_name(self, alias_name: str) -> str:
        return self._store.validate_name(alias_name)

    def create_alias(
        self,
        alias_name: str,
        command: str,
        description: str | None = None,
        source_history_id: str | None = None,
        *,
        overwrite: bool = False,
    ) -> CommandAlias:
        self._store.validate_name(alias_name, command)
        self._syntax_checker(command)

        now = datetime.now().astimezone()
        alias = CommandAlias(
            alias_id=str(uuid4()),
            alias_name=alias_name,
            command=command,
            description=description,
            source_history_id=source_history_id,
            created_at=now,
            updated_at=now,
        )
        if overwrite:
            return self._store.upsert_preserving_identity(alias)
        if not self._store.insert_if_absent(alias):
            raise AliasAlreadyExistsError(alias_name)
        return alias

    def update_alias(
        self,
        alias_id: str,
        *,
        alias_name: str | None = None,
        command: str | None = None,
        description: str | None | _Unset = _UNSET,
        overwrite: bool = False,
    ) -> CommandAlias:
        if alias_name is not None:
            self._store.validate_name(alias_name)
        if command is not None:
            if not command.strip():
                raise AliasValidationError("EMPTY_ALIAS_COMMAND")
            self._syntax_checker(command)

        def apply_update(aliases: list[CommandAlias]) -> list[CommandAlias]:
            index = next(
                (i for i, alias in enumerate(aliases) if alias.alias_id == alias_id),
                None,
            )
            if index is None:
                raise AliasNotFoundError(alias_id)

            current = aliases[index]
            updated_name = alias_name if alias_name is not None else current.alias_name
            updated_command = command if command is not None else current.command
            self._store.validate_name(updated_name, updated_command)
            conflicting = next(
                (
                    i
                    for i, alias in enumerate(aliases)
                    if alias.alias_name == updated_name and alias.alias_id != alias_id
                ),
                None,
            )
            if conflicting is not None:
                if not overwrite:
                    raise AliasAlreadyExistsError(updated_name)
                del aliases[conflicting]
                if conflicting < index:
                    index -= 1

            aliases[index] = replace(
                current,
                alias_name=updated_name,
                command=updated_command,
                description=(
                    current.description
                    if isinstance(description, _Unset)
                    else description
                ),
                updated_at=datetime.now().astimezone(),
            )
            return aliases

        updated_aliases = self._store.mutate_aliases(apply_update)
        return next(alias for alias in updated_aliases if alias.alias_id == alias_id)

    def delete_alias(self, alias_id: str) -> None:
        def remove_alias(aliases: list[CommandAlias]) -> list[CommandAlias]:
            remaining = [alias for alias in aliases if alias.alias_id != alias_id]
            if len(remaining) == len(aliases):
                raise AliasNotFoundError(alias_id)
            return remaining

        self._store.mutate_aliases(remove_alias)
