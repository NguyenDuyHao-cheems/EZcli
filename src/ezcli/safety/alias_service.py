"""Business operations for creating and managing command aliases."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from enum import Enum
from uuid import uuid4

from ezcli.domain.models import CommandAlias
from ezcli.safety.aliases import (
    AliasAlreadyExistsError,
    AliasConfirmation,
    AliasConfirmationStaleError,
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
            env={"PATH": os.defpath},
        )
    except FileNotFoundError as exc:
        raise AliasValidationError("BASH_UNAVAILABLE") from exc
    except subprocess.TimeoutExpired as exc:
        raise AliasValidationError("BASH_VALIDATION_TIMEOUT") from exc
    except ValueError as exc:
        raise AliasValidationError("INVALID_ALIAS_COMMAND", str(exc)) from exc
    except OSError as exc:
        raise AliasValidationError("BASH_VALIDATION_FAILED", str(exc)) from exc

    if result.returncode != 0:
        raise AliasValidationError(
            "INVALID_ALIAS_COMMAND",
            result.stderr.strip() or None,
        )


def _next_updated_at(previous: datetime) -> datetime:
    now = datetime.now().astimezone()
    return now if now > previous else previous + timedelta(microseconds=1)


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
        confirmation: AliasConfirmation | None = None,
    ) -> CommandAlias:
        self._store.validate_name(
            alias_name,
            command,
            check_system_command=False,
        )
        self._syntax_checker(command)

        new_alias_id = str(uuid4())

        def create_or_overwrite(
            aliases: list[CommandAlias], persisted: Sequence[CommandAlias]
        ) -> list[CommandAlias]:
            index = next(
                (
                    i
                    for i, alias in enumerate(aliases)
                    if alias.alias_name == alias_name
                ),
                None,
            )
            if index is None:
                if confirmation is not None:
                    raise AliasConfirmationStaleError(alias_name)
                self._store.validate_name(alias_name, command)
                now = datetime.now().astimezone()
                aliases.append(
                    CommandAlias(
                        alias_id=new_alias_id,
                        alias_name=alias_name,
                        command=command,
                        description=description,
                        source_history_id=source_history_id,
                        created_at=now,
                        updated_at=now,
                    )
                )
                return aliases

            existing = aliases[index]
            persisted_target = persisted[index]
            if not overwrite:
                raise AliasAlreadyExistsError(
                    alias_name,
                    AliasConfirmation(
                        alias_name=alias_name,
                        target_alias_id=existing.alias_id,
                        target_updated_at=existing.updated_at,
                        target_snapshot=persisted_target,
                    ),
                )
            if not self._matches_confirmation(
                confirmation,
                alias_name=alias_name,
                target=persisted_target,
            ):
                raise AliasConfirmationStaleError(alias_name)

            aliases[index] = replace(
                existing,
                command=command,
                description=description,
                source_history_id=source_history_id,
                updated_at=_next_updated_at(existing.updated_at),
            )
            return aliases

        updated = self._store.mutate_aliases_with_snapshot(create_or_overwrite)
        return next(alias for alias in updated if alias.alias_name == alias_name)

    def update_alias(
        self,
        alias_id: str,
        *,
        alias_name: str | None = None,
        command: str | None = None,
        description: str | None | _Unset = _UNSET,
        overwrite: bool = False,
        confirmation: AliasConfirmation | None = None,
        expected_source: CommandAlias | None = None,
    ) -> CommandAlias:
        if alias_name is not None:
            self._store.validate_name(alias_name, check_system_command=False)
        if command is not None:
            if not command.strip():
                raise AliasValidationError("EMPTY_ALIAS_COMMAND")
            self._syntax_checker(command)

        def apply_update(
            aliases: list[CommandAlias], persisted: Sequence[CommandAlias]
        ) -> list[CommandAlias]:
            index = next(
                (i for i, alias in enumerate(aliases) if alias.alias_id == alias_id),
                None,
            )
            if index is None:
                raise AliasNotFoundError(alias_id)

            current = aliases[index]
            persisted_source = persisted[index]
            if expected_source is not None and persisted_source != expected_source:
                raise AliasConfirmationStaleError(persisted_source.alias_name)

            updated_name = alias_name if alias_name is not None else current.alias_name
            updated_command = command if command is not None else current.command
            if updated_name != current.alias_name:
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
                persisted_target = persisted[conflicting]
                if not overwrite:
                    raise AliasAlreadyExistsError(
                        updated_name,
                        AliasConfirmation(
                            alias_name=updated_name,
                            target_alias_id=aliases[conflicting].alias_id,
                            target_updated_at=aliases[conflicting].updated_at,
                            source_alias_id=current.alias_id,
                            source_updated_at=current.updated_at,
                            target_snapshot=persisted_target,
                            source_snapshot=persisted_source,
                        ),
                    )
                if not self._matches_confirmation(
                    confirmation,
                    alias_name=updated_name,
                    target=persisted_target,
                    source=persisted_source,
                ):
                    raise AliasConfirmationStaleError(updated_name)
                del aliases[conflicting]
                if conflicting < index:
                    index -= 1
            elif confirmation is not None:
                raise AliasConfirmationStaleError(updated_name)

            aliases[index] = replace(
                current,
                alias_name=updated_name,
                command=updated_command,
                description=(
                    current.description
                    if isinstance(description, _Unset)
                    else description
                ),
                updated_at=_next_updated_at(current.updated_at),
            )
            return aliases

        updated_aliases = self._store.mutate_aliases_with_snapshot(apply_update)
        return next(alias for alias in updated_aliases if alias.alias_id == alias_id)

    @staticmethod
    def _matches_confirmation(
        confirmation: AliasConfirmation | None,
        *,
        alias_name: str,
        target: CommandAlias,
        source: CommandAlias | None = None,
    ) -> bool:
        if confirmation is None:
            return False
        return (
            confirmation.alias_name == alias_name
            and confirmation.target_alias_id == target.alias_id
            and confirmation.target_updated_at == target.updated_at
            and confirmation.target_snapshot == target
            and confirmation.source_alias_id
            == (source.alias_id if source is not None else None)
            and confirmation.source_updated_at
            == (source.updated_at if source is not None else None)
            and confirmation.source_snapshot == source
        )

    def delete_alias(
        self,
        alias_id: str,
        *,
        expected_snapshot: CommandAlias | None = None,
    ) -> None:
        def remove_alias(
            aliases: list[CommandAlias], persisted: Sequence[CommandAlias]
        ) -> list[CommandAlias]:
            index = next(
                (i for i, alias in enumerate(aliases) if alias.alias_id == alias_id),
                None,
            )
            if index is None:
                raise AliasNotFoundError(alias_id)
            if expected_snapshot is not None and persisted[index] != expected_snapshot:
                raise AliasConfirmationStaleError(persisted[index].alias_name)
            return [alias for i, alias in enumerate(aliases) if i != index]

        self._store.mutate_aliases_with_snapshot(remove_alias)
