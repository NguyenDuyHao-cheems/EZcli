"""Shared JSON helper: strict reads, atomic writes, corrupt files kept intact.

Contract: storage_contract.md §3-§6.

* Every write goes ``validate -> serialize -> temp file -> fsync -> os.replace``.
  Invalid data never touches the disk.
* A file that fails to parse or validate is never modified. Further writes to it
  are refused (``E_WRITE_BLOCKED_CORRUPT``) until a later read succeeds, i.e. the
  user repaired or moved the file.
* A missing file is initialised from ``default_factory``. An existing file, even a
  0-byte one, is never silently re-initialised.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from ezcli.storage.errors import (
    SchemaViolation,
    StorageError,
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    StorageWriteError,
)

type JsonValue = (
    dict[str, JsonValue] | list[JsonValue] | str | int | float | bool | None
)
type Validator = Callable[[JsonValue], None]

# Errors that mean "the content on disk is bad": writes are blocked afterwards.
_CONTENT_ERRORS = frozenset(
    {
        StorageErrorCode.JSON_MALFORMED,
        StorageErrorCode.SHAPE,
        StorageErrorCode.SCHEMA_INVALID,
        StorageErrorCode.DUPLICATE_PK,
        StorageErrorCode.UNIQUE_VIOLATION,
        StorageErrorCode.FK_MISSING,
    }
)


def _reject_constant(name: str) -> None:
    raise ValueError(f"non-standard JSON constant: {name}")


def _os_error_code(ex: OSError) -> StorageErrorCode:
    if isinstance(ex, PermissionError):
        return StorageErrorCode.PERMISSION_DENIED
    return StorageErrorCode.IO


class JsonStore:
    """One instance per process; it remembers which files are known to be corrupt."""

    def __init__(self) -> None:
        self._corrupt: dict[Path, Validator | None] = {}
        self._validated: dict[Path, tuple[bytes, Validator | None]] = {}

    # ------------------------------------------------------------------ read
    def load(
        self,
        path: Path,
        *,
        default_factory: Callable[[], JsonValue],
        validate: Validator | None = None,
    ) -> JsonValue:
        """Read ``path``; create it from ``default_factory`` only if it is missing."""
        path = Path(path)
        data = self.load_existing(path, validate=validate)
        if data is None:
            return self._initialise(path, default_factory, validate)
        return data

    def load_existing(
        self, path: Path, *, validate: Validator | None = None
    ) -> JsonValue | None:
        """Read ``path``; ``None`` if it does not exist. Never creates or writes.

        For read-only callers (the history query service): a missing file must not be
        initialised here, or a concurrent first write could be overwritten with ``[]``.
        """
        path = Path(path)
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as ex:
            raise StorageReadError(
                _os_error_code(ex), path, f"read failed: {ex}"
            ) from ex

        data = self._parse(path, raw)
        self._validate(path, data, validate, mark_corrupt=True)
        key = self._key(path)
        self._corrupt.pop(key, None)
        self._validated[key] = (self._fingerprint(raw), validate)
        return data

    def _initialise(
        self,
        path: Path,
        default_factory: Callable[[], JsonValue],
        validate: Validator | None,
    ) -> JsonValue:
        data = default_factory()
        self._validate(path, data, validate, mark_corrupt=False)
        payload = self._serialise(path, data)
        self._atomic_write(path, payload)
        self._validated[self._key(path)] = (self._fingerprint(payload), validate)
        return data

    def _parse(self, path: Path, raw: bytes) -> JsonValue:
        try:
            # utf-8-sig: tolerate a BOM added by Windows editors; we never write one.
            text = raw.decode("utf-8-sig")
            parsed: JsonValue = json.loads(text, parse_constant=_reject_constant)
        except ValueError as ex:  # UnicodeDecodeError and JSONDecodeError
            err = StorageReadError(
                StorageErrorCode.JSON_MALFORMED, path, f"invalid JSON: {ex}"
            )
            self._corrupt.setdefault(self._key(path), None)
            raise err from ex
        return parsed

    # ----------------------------------------------------------------- write
    def write(
        self, path: Path, data: JsonValue, *, validate: Validator | None = None
    ) -> None:
        """Validate, then replace ``path`` atomically."""
        path = Path(path)
        self.validate_for_write(path, data, validate=validate)
        self._guard_existing_file(path, validate)
        payload = self._serialise(path, data)
        self._atomic_write(path, payload)
        self._validated[self._key(path)] = (self._fingerprint(payload), validate)

    def update(
        self,
        path: Path,
        fn: Callable[[JsonValue], JsonValue],
        *,
        default_factory: Callable[[], JsonValue],
        validate: Validator | None = None,
    ) -> JsonValue:
        """Read -> ``fn`` -> validate -> write. ``fn`` must return the new value."""
        path = Path(path)
        current = self.load(path, default_factory=default_factory, validate=validate)
        try:
            new = fn(current)
        except SchemaViolation as ex:
            raise StorageValidationError(ex.code, path, ex.detail) from ex
        self.write(path, new, validate=validate)
        return new

    def backup_once(self, path: Path, suffix: str = ".pre-migration") -> Path | None:
        """Copy ``path`` to ``<name><suffix>`` unless that copy already exists."""
        path = Path(path)
        target = path.with_name(path.name + suffix)
        if target.exists():
            return target
        if not path.exists():
            return None
        tmp: Path | None = None
        try:
            fd, name = tempfile.mkstemp(
                dir=path.parent, prefix=f".{path.name}.", suffix=".bak"
            )
            os.close(fd)
            tmp = Path(name)
            shutil.copyfile(path, tmp)
            os.replace(tmp, target)
        except OSError as ex:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
            raise StorageWriteError(
                _os_error_code(ex), path, f"backup failed: {ex}"
            ) from ex
        return target

    # --------------------------------------------------------------- helpers
    @staticmethod
    def _key(path: Path) -> Path:
        return path.resolve()

    def validate_for_write(
        self, path: Path, data: JsonValue, *, validate: Validator | None
    ) -> None:
        """Check a proposed payload before reading related files."""
        self._validate(path, data, validate, mark_corrupt=False)

    def _guard_existing_file(self, path: Path, validate: Validator | None) -> None:
        """Refuse to replace an existing file unless its contents are valid."""
        key = self._key(path)
        if validate is None:
            validate = self._corrupt.get(key)
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            self._validated.pop(key, None)
            self._corrupt.pop(key, None)
            return
        except OSError as ex:
            raise StorageWriteError(
                _os_error_code(ex),
                path,
                f"cannot verify existing file before write: {ex}",
            ) from ex

        try:
            existing = self._parse(path, raw)
            cached = self._validated.get(key)
            if (
                cached is None
                or cached[0] != self._fingerprint(raw)
                or cached[1] is not validate
            ):
                self._validate(path, existing, validate, mark_corrupt=True)
        except StorageError as ex:
            raise StorageWriteError(
                StorageErrorCode.WRITE_BLOCKED_CORRUPT,
                path,
                f"existing file is corrupt ({ex.code}); repair or move it first",
            ) from ex
        self._corrupt.pop(key, None)
        self._validated[key] = (self._fingerprint(raw), validate)

    @staticmethod
    def _fingerprint(raw: bytes) -> bytes:
        return hashlib.sha256(raw).digest()

    def _validate(
        self,
        path: Path,
        data: JsonValue,
        validate: Validator | None,
        *,
        mark_corrupt: bool,
    ) -> None:
        if validate is None:
            return
        try:
            validate(data)
        except SchemaViolation as ex:
            err = StorageValidationError(ex.code, path, ex.detail)
            if mark_corrupt and ex.code in _CONTENT_ERRORS:
                self._corrupt[self._key(path)] = validate
            if ex.code is StorageErrorCode.SHAPE and mark_corrupt:
                raise StorageReadError(ex.code, path, ex.detail) from ex
            raise err from ex

    @staticmethod
    def _serialise(path: Path, data: JsonValue) -> bytes:
        try:
            text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
            return (text + "\n").encode("utf-8")
        except (TypeError, ValueError) as ex:
            raise StorageValidationError(
                StorageErrorCode.SCHEMA_INVALID, path, f"cannot serialise: {ex}"
            ) from ex

    @staticmethod
    def _atomic_write(path: Path, payload: bytes) -> None:
        """temp file in the same directory -> fsync -> os.replace."""
        tmp: Path | None = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd, name = tempfile.mkstemp(
                dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
            )
            tmp = Path(name)  # mkstemp creates it with mode 0600 on POSIX
            try:
                handle = os.fdopen(fd, "wb")
            except BaseException:
                os.close(fd)  # fdopen did not take ownership of the descriptor
                raise
            with handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
            tmp = None
        except OSError as ex:
            raise StorageWriteError(
                _os_error_code(ex), path, f"write failed: {ex}"
            ) from ex
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        JsonStore._fsync_directory(path.parent)

    @staticmethod
    def _fsync_directory(directory: Path) -> None:
        """Best effort: make the rename durable (POSIX only)."""
        if os.name != "posix":
            return
        try:
            fd = os.open(directory, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(fd)
        except OSError:
            pass
        finally:
            os.close(fd)
