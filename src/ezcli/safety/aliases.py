"""Validation and JSON persistence for command aliases."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Final

from ezcli.domain.models import CommandAlias
from ezcli.storage.errors import StorageErrorCode, StorageValidationError
from ezcli.storage.history_store import HISTORY_FILENAME, HistoryStore
from ezcli.storage.json_store import JsonStore, JsonValue
from ezcli.storage.paths import storage_path
from ezcli.storage.validation import (
    is_uuid4,
    parse_timestamp,
    require_array,
    require_keys,
    violation,
)

ALIASES_FILENAME: Final = "aliases.json"
ALIAS_NAME_PATTERN: Final = re.compile(r"^[a-zA-Z0-9_-]{1,50}$")

RESERVED_LINUX_COMMANDS: Final = frozenset(
    {
        "alias",
        "apt",
        "awk",
        "bash",
        "cat",
        "cd",
        "chmod",
        "chown",
        "cp",
        "curl",
        "cut",
        "dd",
        "df",
        "du",
        "echo",
        "env",
        "exit",
        "export",
        "find",
        "git",
        "grep",
        "head",
        "history",
        "kill",
        "less",
        "ln",
        "ls",
        "man",
        "mkdir",
        "mkfs",
        "more",
        "mount",
        "mv",
        "nano",
        "passwd",
        "ping",
        "poweroff",
        "ps",
        "pwd",
        "reboot",
        "rm",
        "rmdir",
        "sed",
        "sh",
        "shutdown",
        "sort",
        "ssh",
        "su",
        "sudo",
        "tail",
        "tar",
        "top",
        "touch",
        "umount",
        "uname",
        "uniq",
        "vi",
        "vim",
        "wc",
        "wget",
        "which",
        "whoami",
        "xargs",
    }
)

ALIAS_KEYS: Final = frozenset(
    {
        "alias_id",
        "alias_name",
        "command",
        "description",
        "source_history_id",
        "created_at",
        "updated_at",
    }
)


def validate_alias_name(
    name: str,
    command: str | None = None,
    *,
    is_system_command: Callable[[str], bool] | None = None,
) -> str:
    """Validate BR-05 and return a success code."""
    if not name.strip():
        raise AliasValidationError("EMPTY_ALIAS_NAME")
    if not ALIAS_NAME_PATTERN.fullmatch(name):
        raise AliasValidationError("INVALID_ALIAS_NAME")
    if name in RESERVED_LINUX_COMMANDS:
        raise AliasValidationError("RESERVED_COMMAND_NAME")
    if is_system_command is not None and is_system_command(name):
        raise AliasValidationError("RESERVED_COMMAND_NAME")
    if command is not None and not command.strip():
        raise AliasValidationError("EMPTY_ALIAS_COMMAND")
    return "OK"


class AliasError(Exception):
    """Base exception for alias operations."""


class AliasValidationError(AliasError):
    """Raised when an alias name or command violates BR-05."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def alias_to_dict(alias: CommandAlias) -> dict[str, JsonValue]:
    return {
        "alias_id": alias.alias_id,
        "alias_name": alias.alias_name,
        "command": alias.command,
        "description": alias.description,
        "source_history_id": alias.source_history_id,
        "created_at": alias.created_at.isoformat(),
        "updated_at": alias.updated_at.isoformat(),
    }


def alias_from_dict(data: dict[str, JsonValue]) -> CommandAlias:
    alias_id = data["alias_id"]
    alias_name = data["alias_name"]
    command = data["command"]
    description = data["description"]
    source_history_id = data["source_history_id"]
    created_at = data["created_at"]
    updated_at = data["updated_at"]
    assert isinstance(alias_id, str)
    assert isinstance(alias_name, str)
    assert isinstance(command, str)
    assert description is None or isinstance(description, str)
    assert source_history_id is None or isinstance(source_history_id, str)
    assert isinstance(created_at, str)
    assert isinstance(updated_at, str)
    return CommandAlias(
        alias_id=alias_id,
        alias_name=alias_name,
        command=command,
        description=description,
        source_history_id=source_history_id,
        created_at=datetime.fromisoformat(created_at),
        updated_at=datetime.fromisoformat(updated_at),
    )


def validate_aliases(
    data: JsonValue,
    *,
    is_system_command: Callable[[str], bool] | None = None,
) -> None:
    """Validate aliases.json against the PA03 schema and BR-05."""
    items = require_array(data, "aliases")
    seen_ids: set[str] = set()
    seen_names: set[str] = set()

    for index, item in enumerate(items):
        where = f"aliases[{index}]"
        if not isinstance(item, dict):
            violation(f"{where}: entry must be an object", StorageErrorCode.SHAPE)
        require_keys(item, ALIAS_KEYS, where)

        alias_id = item["alias_id"]
        if not is_uuid4(alias_id):
            violation(f"{where}.alias_id: must be canonical lowercase UUID v4")
        assert isinstance(alias_id, str)
        if alias_id in seen_ids:
            violation(
                f"{where}.alias_id: duplicate alias_id {alias_id!r}",
                StorageErrorCode.DUPLICATE_PK,
            )
        seen_ids.add(alias_id)

        alias_name = item["alias_name"]
        if not isinstance(alias_name, str) or not ALIAS_NAME_PATTERN.fullmatch(
            alias_name
        ):
            violation(f"{where}.alias_name: must match {ALIAS_NAME_PATTERN.pattern!r}")
        if alias_name in seen_names:
            violation(
                f"{where}.alias_name: duplicate alias_name {alias_name!r}",
                StorageErrorCode.UNIQUE_VIOLATION,
            )
        seen_names.add(alias_name)

        command = item["command"]
        if not isinstance(command, str) or not command.strip():
            violation(f"{where}.command: must be a non-empty string")
        try:
            validate_alias_name(
                alias_name,
                command,
                is_system_command=is_system_command,
            )
        except AliasValidationError as ex:
            violation(f"{where}: BR-05 validation failed ({ex.code})")

        description = item["description"]
        if description is not None and not isinstance(description, str):
            violation(f"{where}.description: must be a string or null")

        source_history_id = item["source_history_id"]
        if source_history_id is not None and not is_uuid4(source_history_id):
            violation(
                f"{where}.source_history_id: "
                "must be a canonical lowercase UUID v4 or null"
            )

        created_at = parse_timestamp(item["created_at"], f"{where}.created_at")
        updated_at = parse_timestamp(item["updated_at"], f"{where}.updated_at")
        if updated_at < created_at:
            violation(f"{where}.updated_at: must not precede created_at")


class AliasStore:
    """Load and persist aliases via the shared atomic JsonStore."""

    def __init__(
        self,
        path: Path | None = None,
        json_store: JsonStore | None = None,
        *,
        history_path: Path | None = None,
        is_system_command: Callable[[str], bool] | None = None,
    ) -> None:
        self.path = Path(path) if path is not None else storage_path(ALIASES_FILENAME)
        self._history_path = (
            Path(history_path)
            if history_path is not None
            else storage_path(HISTORY_FILENAME)
        )
        self._json_store = json_store if json_store is not None else JsonStore()
        self._is_system_command = is_system_command

    def load(self) -> list[CommandAlias]:
        aliases = self._read_aliases()
        referenced_ids = {
            alias.source_history_id
            for alias in aliases
            if alias.source_history_id is not None
        }
        if not referenced_ids:
            return aliases

        history_ids = self._history_ids()
        repaired = [
            replace(alias, source_history_id=None)
            if alias.source_history_id is not None
            and alias.source_history_id not in history_ids
            else alias
            for alias in aliases
        ]
        if repaired != aliases:
            self._write_aliases(repaired)
        return repaired

    def _read_aliases(self) -> list[CommandAlias]:
        raw = self._json_store.load(
            self.path,
            default_factory=lambda: [],
            validate=self._validate_aliases,
        )
        assert isinstance(raw, list)
        return [alias_from_dict(item) for item in raw if isinstance(item, dict)]

    def save(self, aliases: Sequence[CommandAlias]) -> None:
        referenced_ids = {
            alias.source_history_id
            for alias in aliases
            if alias.source_history_id is not None
        }
        if referenced_ids:
            missing_ids = referenced_ids - self._history_ids()
            if missing_ids:
                raise StorageValidationError(
                    StorageErrorCode.FK_MISSING,
                    self.path,
                    "aliases reference missing history entries: "
                    + ", ".join(sorted(missing_ids)),
                )
        self._write_aliases(aliases)

    def _write_aliases(self, aliases: Sequence[CommandAlias]) -> None:
        payload: list[JsonValue] = [alias_to_dict(alias) for alias in aliases]
        self._json_store.write(
            self.path,
            payload,
            validate=self._validate_aliases,
        )

    def _validate_aliases(self, data: JsonValue) -> None:
        validate_aliases(data, is_system_command=self._is_system_command)

    def _history_ids(self) -> set[str]:
        history = HistoryStore(self._json_store, self._history_path)
        return {record.history_id for record in history.load()}

    def get_by_name(self, alias_name: str) -> CommandAlias | None:
        for alias in self.load():
            if alias.alias_name == alias_name:
                return alias
        return None

    def upsert(self, alias: CommandAlias) -> CommandAlias:
        aliases = self.load()
        replaced = False
        updated: list[CommandAlias] = []
        for existing in aliases:
            if existing.alias_name == alias.alias_name:
                updated.append(alias)
                replaced = True
            else:
                updated.append(existing)
        if not replaced:
            updated.append(alias)
        self.save(updated)
        return alias

    def delete(self, alias_name: str) -> bool:
        aliases = self.load()
        remaining = [alias for alias in aliases if alias.alias_name != alias_name]
        if len(remaining) == len(aliases):
            return False
        self.save(remaining)
        return True

    def clear_source_history(self, history_id: str) -> int:
        aliases = self._read_aliases()
        referenced_ids = {
            alias.source_history_id
            for alias in aliases
            if alias.source_history_id is not None
        }
        history_ids = self._history_ids() if referenced_ids else set()
        changed = sum(alias.source_history_id == history_id for alias in aliases)
        updated = [
            replace(alias, source_history_id=None)
            if alias.source_history_id is not None
            and (
                alias.source_history_id == history_id
                or alias.source_history_id not in history_ids
            )
            else alias
            for alias in aliases
        ]
        if updated != aliases:
            self._write_aliases(updated)
        return changed
