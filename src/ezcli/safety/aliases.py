"""Validation and JSON persistence for command aliases."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from fcntl import LOCK_EX, flock
from functools import lru_cache
from pathlib import Path
from typing import Final

from ezcli.domain.models import CommandAlias
from ezcli.storage.errors import (
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    StorageWriteError,
)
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
    check_system_command: bool = True,
) -> str:
    """Validate BR-05 and return a success code."""
    if not name.strip():
        raise AliasValidationError("EMPTY_ALIAS_NAME")
    if not ALIAS_NAME_PATTERN.fullmatch(name):
        raise AliasValidationError("INVALID_ALIAS_NAME")
    if name in RESERVED_LINUX_COMMANDS:
        raise AliasValidationError("RESERVED_COMMAND_NAME")
    if check_system_command:
        checker = (
            is_system_command if is_system_command is not None else _is_linux_command
        )
        if checker(name):
            raise AliasValidationError("RESERVED_COMMAND_NAME")
    if command is not None and not command.strip():
        raise AliasValidationError("EMPTY_ALIAS_COMMAND")
    return "OK"


def _is_linux_command(name: str) -> bool:
    return shutil.which(name) is not None or name in _bash_command_names()


@lru_cache(maxsize=1)
def _bash_command_names() -> frozenset[str]:
    try:
        result = subprocess.run(
            [
                "bash",
                "--noprofile",
                "--norc",
                "-c",
                "compgen -b; compgen -k",
            ],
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
    except (OSError, ValueError) as exc:
        raise AliasValidationError("BASH_VALIDATION_FAILED", str(exc)) from exc
    if result.returncode != 0:
        raise AliasValidationError(
            "BASH_VALIDATION_FAILED",
            result.stderr.strip() or None,
        )
    return frozenset(result.stdout.splitlines())


class AliasError(Exception):
    """Base exception for alias operations."""


class AliasValidationError(AliasError):
    """Raised when an alias name or command violates BR-05."""

    _MESSAGES: Final = {
        "EMPTY_ALIAS_NAME": "Tên alias không được để trống.",
        "INVALID_ALIAS_NAME": (
            "Tên alias chỉ được chứa chữ, số, _ hoặc - (tối đa 50 ký tự)."
        ),
        "RESERVED_COMMAND_NAME": "Tên alias trùng với lệnh hệ thống.",
        "EMPTY_ALIAS_COMMAND": "Câu lệnh alias không được để trống.",
        "INVALID_ALIAS_COMMAND": "Cú pháp câu lệnh Bash không hợp lệ.",
        "BASH_UNAVAILABLE": "Không tìm thấy Bash để kiểm tra cú pháp câu lệnh.",
        "BASH_VALIDATION_TIMEOUT": "Kiểm tra cú pháp câu lệnh Bash đã quá thời gian.",
        "BASH_VALIDATION_FAILED": (
            "Không thể khởi chạy Bash để kiểm tra cú pháp câu lệnh."
        ),
    }

    def __init__(self, code: str, detail: str | None = None) -> None:
        message = self._MESSAGES.get(code, code)
        if detail:
            message = f"{message} {detail}"
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class AliasConfirmation:
    """Snapshot of the records shown when an overwrite was requested."""

    alias_name: str
    target_alias_id: str
    target_updated_at: datetime
    source_alias_id: str | None = None
    source_updated_at: datetime | None = None
    target_snapshot: CommandAlias | None = None
    source_snapshot: CommandAlias | None = None


class AliasAlreadyExistsError(AliasError):
    """Raised when a duplicate alias requires explicit overwrite confirmation."""

    def __init__(
        self,
        alias_name: str,
        confirmation: AliasConfirmation,
    ) -> None:
        super().__init__(
            "Tên alias này đã tồn tại. Bạn có muốn ghi đè lên câu lệnh cũ không?"
        )
        self.alias_name = alias_name
        self.confirmation = confirmation


class AliasConfirmationStaleError(AliasError):
    """Raised when an alias changed after the user confirmed an overwrite."""

    def __init__(self, alias_name: str) -> None:
        super().__init__(
            f"Alias '{alias_name}' đã thay đổi sau khi xác nhận. "
            "Vui lòng kiểm tra và xác nhận lại."
        )
        self.alias_name = alias_name


class AliasNotFoundError(AliasError):
    """Raised when an alias requested for update or deletion does not exist."""

    def __init__(self, alias_id: str) -> None:
        super().__init__(f"Không tìm thấy alias có ID {alias_id}.")
        self.alias_id = alias_id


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
) -> None:
    """Validate aliases.json schema and stable reserved command names."""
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
        if alias_name in RESERVED_LINUX_COMMANDS:
            violation(f"{where}: BR-05 validation failed (RESERVED_COMMAND_NAME)")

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

    @contextmanager
    def _locked(self) -> Iterator[None]:
        # The directory inode stays stable when JsonStore replaces aliases.json.
        directory = self.path.parent
        try:
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
        except OSError as exc:
            raise StorageWriteError(
                StorageErrorCode.PERMISSION_DENIED
                if isinstance(exc, PermissionError)
                else StorageErrorCode.IO,
                self.path,
                f"cannot open alias directory: {exc}",
            ) from exc
        try:
            try:
                flock(fd, LOCK_EX)
            except OSError as exc:
                raise StorageWriteError(
                    StorageErrorCode.IO, self.path, f"cannot lock aliases: {exc}"
                ) from exc
            yield
        finally:
            os.close(fd)

    def load(self) -> list[CommandAlias]:
        with self._locked():
            aliases = self._read_aliases()
        missing_ids = self._missing_history_ids(aliases)
        if not missing_ids:
            return aliases

        with self._locked():
            current = self._read_aliases()
            repaired = self._repair_sources(current, missing_ids)
            if repaired != current:
                self._write_aliases(repaired)
            return repaired

    @staticmethod
    def _repair_sources(
        aliases: Sequence[CommandAlias], missing_ids: set[str]
    ) -> list[CommandAlias]:
        return [
            replace(alias, source_history_id=None)
            if alias.source_history_id in missing_ids
            else alias
            for alias in aliases
        ]

    def _missing_history_ids(self, aliases: Sequence[CommandAlias]) -> set[str]:
        referenced_ids = {
            alias.source_history_id
            for alias in aliases
            if alias.source_history_id is not None
        }
        return referenced_ids - self._history_ids() if referenced_ids else set()

    def _read_aliases(self, *, create_missing: bool = True) -> list[CommandAlias]:
        if create_missing:
            raw = self._json_store.load(
                self.path,
                default_factory=lambda: [],
                validate=self._validate_aliases,
            )
        else:
            raw = self._json_store.load_existing(
                self.path,
                validate=self._validate_aliases,
            )
            if raw is None:
                return []
        assert isinstance(raw, list)
        return [alias_from_dict(item) for item in raw if isinstance(item, dict)]

    def save(self, aliases: Sequence[CommandAlias]) -> None:
        with self._locked():
            try:
                existing = self._read_aliases(create_missing=False)
            except (StorageReadError, StorageValidationError):
                existing = None
            self._validate_new_aliases(aliases)
            if existing is not None:
                self._validate_changed_names(existing, aliases)
            self._write_aliases(aliases)

    def _validate_new_aliases(self, aliases: Sequence[CommandAlias]) -> None:
        payload: list[JsonValue] = [alias_to_dict(alias) for alias in aliases]
        self._json_store.validate_for_write(
            self.path, payload, validate=self._validate_aliases
        )
        missing_ids = self._missing_history_ids(aliases)
        if missing_ids:
            raise StorageValidationError(
                StorageErrorCode.FK_MISSING,
                self.path,
                "aliases reference missing history entries: "
                + ", ".join(sorted(missing_ids)),
            )

    def _validate_changed_names(
        self,
        existing: Sequence[CommandAlias],
        updated: Sequence[CommandAlias],
    ) -> None:
        existing_names = {alias.alias_id: alias.alias_name for alias in existing}
        for alias in updated:
            if existing_names.get(alias.alias_id) != alias.alias_name:
                try:
                    self.validate_name(alias.alias_name)
                except AliasValidationError as ex:
                    raise StorageValidationError(
                        StorageErrorCode.SCHEMA_INVALID,
                        self.path,
                        f"alias name failed BR-05 validation ({ex.code})",
                    ) from ex

    def _write_aliases(self, aliases: Sequence[CommandAlias]) -> None:
        payload: list[JsonValue] = [alias_to_dict(alias) for alias in aliases]
        self._json_store.write(
            self.path,
            payload,
            validate=self._validate_aliases,
        )

    def _validate_aliases(self, data: JsonValue) -> None:
        validate_aliases(data)

    def validate_name(
        self,
        alias_name: str,
        command: str | None = None,
        *,
        check_system_command: bool = True,
    ) -> str:
        return validate_alias_name(
            alias_name,
            command,
            is_system_command=self._is_system_command,
            check_system_command=check_system_command,
        )

    def _history_ids(self) -> set[str]:
        if not self._history_path.exists():
            return set()
        history = HistoryStore(self._json_store, self._history_path)
        return {record.history_id for record in history.load()}

    def get_by_name(self, alias_name: str) -> CommandAlias | None:
        for alias in self.load():
            if alias.alias_name == alias_name:
                return alias
        return None

    def upsert(self, alias: CommandAlias) -> CommandAlias:
        self._validate_new_aliases([alias])

        def replace_by_name(aliases: list[CommandAlias]) -> list[CommandAlias]:
            for index, existing in enumerate(aliases):
                if existing.alias_name == alias.alias_name:
                    aliases[index] = alias
                    break
            else:
                aliases.append(alias)
            return aliases

        self.mutate_aliases(replace_by_name)
        return alias

    def insert_if_absent(self, alias: CommandAlias) -> bool:
        def insert(aliases: list[CommandAlias]) -> list[CommandAlias]:
            if any(item.alias_name == alias.alias_name for item in aliases):
                raise _AliasAlreadyPresent
            return [*aliases, alias]

        try:
            self.mutate_aliases(insert)
        except _AliasAlreadyPresent:
            return False
        return True

    def upsert_preserving_identity(self, alias: CommandAlias) -> CommandAlias:
        self._validate_new_aliases([alias])
        saved = alias

        def upsert(aliases: list[CommandAlias]) -> list[CommandAlias]:
            nonlocal saved
            for index, existing in enumerate(aliases):
                if existing.alias_name == alias.alias_name:
                    now = datetime.now().astimezone()
                    if now <= existing.updated_at:
                        now = existing.updated_at + timedelta(microseconds=1)
                    saved = replace(
                        alias,
                        alias_id=existing.alias_id,
                        created_at=existing.created_at,
                        updated_at=now,
                    )
                    aliases[index] = saved
                    break
            else:
                aliases.append(alias)
            return aliases

        self.mutate_aliases(upsert)
        return saved

    def mutate_aliases(
        self,
        mutation: Callable[[list[CommandAlias]], list[CommandAlias]],
    ) -> list[CommandAlias]:
        return self.mutate_aliases_with_snapshot(lambda aliases, _: mutation(aliases))

    def mutate_aliases_with_snapshot(
        self,
        mutation: Callable[
            [list[CommandAlias], Sequence[CommandAlias]], list[CommandAlias]
        ],
    ) -> list[CommandAlias]:
        """Pass both the repaired aliases and their persisted versions under lock."""
        return self._mutate_aliases(mutation, repair_before_mutation=True)

    def _mutate_aliases(
        self,
        mutation: Callable[
            [list[CommandAlias], Sequence[CommandAlias]], list[CommandAlias]
        ],
        *,
        repair_before_mutation: bool,
    ) -> list[CommandAlias]:
        with self._locked():
            aliases = self._read_aliases(create_missing=False)
            working = (
                self._repair_sources(aliases, self._missing_history_ids(aliases))
                if repair_before_mutation
                else aliases
            )
            updated = mutation(working, tuple(aliases))
            if not repair_before_mutation:
                updated = self._repair_sources(
                    updated,
                    self._missing_history_ids(updated),
                )
            self._validate_new_aliases(updated)
            self._validate_changed_names(aliases, updated)
            if updated != aliases:
                self._write_aliases(updated)
            return updated

    def delete(self, alias_name: str) -> bool:
        deleted = False

        def remove(aliases: list[CommandAlias]) -> list[CommandAlias]:
            nonlocal deleted
            remaining = [alias for alias in aliases if alias.alias_name != alias_name]
            deleted = len(remaining) != len(aliases)
            return remaining

        self.mutate_aliases(remove)
        return deleted

    def clear_source_history(self, history_id: str) -> int:
        changed = 0

        def clear(
            aliases: list[CommandAlias], _: Sequence[CommandAlias]
        ) -> list[CommandAlias]:
            nonlocal changed
            changed = sum(alias.source_history_id == history_id for alias in aliases)
            return self._repair_sources(aliases, {history_id})

        self._mutate_aliases(clear, repair_before_mutation=False)
        return changed


class _AliasAlreadyPresent(Exception):
    """Internal control flow for an insert that must not write on collision."""
