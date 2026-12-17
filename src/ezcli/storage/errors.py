"""Error types shared by every JSON-backed store.

The data layer only raises raw, typed errors.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path


class StorageErrorCode(StrEnum):
    """Stable error codes. The ``detail`` text is a log hint, not an API."""

    JSON_MALFORMED = "E_JSON_MALFORMED"
    SHAPE = "E_SHAPE"
    SCHEMA_INVALID = "E_SCHEMA_INVALID"
    DUPLICATE_PK = "E_DUPLICATE_PK"
    UNIQUE_VIOLATION = "E_UNIQUE_VIOLATION"
    FK_MISSING = "E_FK_MISSING"
    PERMISSION_DENIED = "E_PERMISSION_DENIED"
    IO = "E_IO"
    WRITE_BLOCKED_CORRUPT = "E_WRITE_BLOCKED_CORRUPT"


class SchemaViolation(Exception):
    """Raised by validators. Carries no path; ``JsonStore`` adds it."""

    def __init__(self, code: StorageErrorCode, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class StorageError(Exception):
    """Base class. The file on disk is never modified when this is raised."""

    def __init__(self, code: StorageErrorCode, path: Path | None, detail: str) -> None:
        super().__init__(f"{code}: {path}: {detail}")
        self.code = code
        self.path = path
        self.detail = detail


class StorageReadError(StorageError):
    """File cannot be read or parsed (malformed JSON, wrong root type, I/O)."""


class StorageWriteError(StorageError):
    """File cannot be written (I/O, permissions, or write blocked by a corrupt file)."""


class StorageValidationError(StorageError):
    """Content violates the schema, a uniqueness rule or a foreign key."""
