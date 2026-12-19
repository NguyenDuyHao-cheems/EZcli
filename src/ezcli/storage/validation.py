"""Small validation primitives shared by the per-file validators."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import NoReturn

from ezcli.storage.errors import SchemaViolation, StorageErrorCode


def violation(
    detail: str, code: StorageErrorCode = StorageErrorCode.SCHEMA_INVALID
) -> NoReturn:
    raise SchemaViolation(code, detail)


def is_uuid4(value: object) -> bool:
    """True only for canonical lowercase UUID v4 strings."""
    if not isinstance(value, str):
        return False
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return False
    return parsed.version == 4 and str(parsed) == value


def is_int(value: object) -> bool:
    """``bool`` is an ``int`` in Python but never a valid JSON number here."""
    return isinstance(value, int) and not isinstance(value, bool)


def parse_timestamp(value: object, where: str) -> datetime:
    """ISO 8601 with a time zone offset is mandatory (PA03)."""
    if not isinstance(value, str):
        violation(f"{where}: timestamp must be a string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        violation(f"{where}: not ISO 8601")
    if parsed.tzinfo is None:
        violation(f"{where}: missing time zone")
    return parsed


def require_object(data: object, where: str) -> Mapping[str, object]:
    if not isinstance(data, dict):
        violation(f"{where}: root must be an object", StorageErrorCode.SHAPE)
    return data


def require_array(data: object, where: str) -> list[object]:
    if not isinstance(data, list):
        violation(f"{where}: root must be an array", StorageErrorCode.SHAPE)
    return data


def require_keys(obj: Mapping[str, object], keys: Iterable[str], where: str) -> None:
    missing = sorted(set(keys) - set(obj))
    if missing:
        violation(f"{where}: missing fields {missing}")


def format_timestamp(value: datetime) -> str:
    """ISO 8601 with offset and millisecond precision (storage_contract.md §2.2)."""
    if value.tzinfo is None:
        raise ValueError("naive datetime is not allowed")
    return value.isoformat(timespec="milliseconds")
