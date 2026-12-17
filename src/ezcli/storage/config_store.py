"""``config.json`` store (PA03 SystemConfig, storage_contract.md §2 and §4)."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final
from urllib.parse import urlparse

from ezcli.storage.errors import StorageErrorCode, StorageValidationError
from ezcli.storage.json_store import JsonStore, JsonValue
from ezcli.storage.paths import storage_path
from ezcli.storage.validation import (
    is_int,
    is_uuid4,
    parse_timestamp,
    require_keys,
    require_object,
    violation,
)

CONFIG_FILENAME: Final = "config.json"
CONFIG_KEYS: Final = (
    "config_id",
    "model_name",
    "api_endpoint",
    "timeout_seconds",
    "temperature",
    "default_shell",
    "confirm_execution",
    "max_history_entries",
    "updated_at",
)
# Fields a caller may change. ``config_id`` is fixed; ``updated_at`` is automatic.
EDITABLE_FIELDS: Final = frozenset(CONFIG_KEYS) - {"config_id", "updated_at"}
SHELLS: Final = ("bash", "zsh", "sh")

Clock = Callable[[], datetime]


def _local_now() -> datetime:
    return datetime.now().astimezone()


def format_timestamp(value: datetime) -> str:
    """ISO 8601 with offset and millisecond precision (storage_contract.md §2.2)."""
    if value.tzinfo is None:
        raise ValueError("naive datetime is not allowed")
    return value.isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class SystemConfig:
    config_id: str
    model_name: str
    api_endpoint: str
    timeout_seconds: int
    temperature: float
    default_shell: str
    confirm_execution: bool
    max_history_entries: int
    updated_at: datetime

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> SystemConfig:
        """Build from a dict that already passed :func:`validate_config`."""
        timestamp = parse_timestamp(data["updated_at"], "config.updated_at")
        return cls(
            config_id=str(data["config_id"]),
            model_name=str(data["model_name"]),
            api_endpoint=str(data["api_endpoint"]),
            timeout_seconds=int(str(data["timeout_seconds"])),
            temperature=float(str(data["temperature"])),
            default_shell=str(data["default_shell"]),
            confirm_execution=data["confirm_execution"] is True,
            max_history_entries=int(str(data["max_history_entries"])),
            updated_at=timestamp,
        )

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "config_id": self.config_id,
            "model_name": self.model_name,
            "api_endpoint": self.api_endpoint,
            "timeout_seconds": self.timeout_seconds,
            "temperature": self.temperature,
            "default_shell": self.default_shell,
            "confirm_execution": self.confirm_execution,
            "max_history_entries": self.max_history_entries,
            "updated_at": format_timestamp(self.updated_at),
        }


def default_config_dict(
    now: datetime, config_id: str | None = None
) -> dict[str, JsonValue]:
    """First-run defaults (storage_contract.md §4)."""
    return {
        "config_id": config_id or str(uuid.uuid4()),
        "model_name": "qwen2.5-coder:3b",
        "api_endpoint": "http://localhost:11434",
        "timeout_seconds": 30,
        "temperature": 0.2,
        "default_shell": "bash",
        "confirm_execution": True,
        "max_history_entries": 1000,
        "updated_at": format_timestamp(now),
    }


def _is_http_url(value: object) -> bool:
    """True for an http(s) URL with a host. ``urlparse`` raises on e.g. ``http://[``."""
    if not isinstance(value, str):
        return False
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def validate_config(data: object) -> None:
    """Raise ``SchemaViolation`` unless ``data`` is a valid ``config.json``."""
    obj = require_object(data, "config")
    require_keys(obj, CONFIG_KEYS, "config")
    if not is_uuid4(obj["config_id"]):
        violation("config.config_id: must be a UUID v4")
    model = obj["model_name"]
    if not isinstance(model, str) or not model.strip():
        violation("config.model_name: must be a non-empty string")
    if not _is_http_url(obj["api_endpoint"]):
        violation("config.api_endpoint: must be an http(s) URL")
    timeout = obj["timeout_seconds"]
    if not is_int(timeout) or not isinstance(timeout, int) or not 5 <= timeout <= 120:
        violation("config.timeout_seconds: integer 5..120")
    temperature = obj["temperature"]
    if (
        isinstance(temperature, bool)
        or not isinstance(temperature, (int, float))
        or not 0.0 <= temperature <= 1.0
    ):
        violation("config.temperature: number 0.0..1.0")
    if obj["default_shell"] not in SHELLS:
        violation("config.default_shell: bash|zsh|sh")
    if obj["confirm_execution"] is not True:
        violation("config.confirm_execution: must always be true")
    limit = obj["max_history_entries"]
    if not is_int(limit) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        violation("config.max_history_entries: integer 1..1000")
    parse_timestamp(obj["updated_at"], "config.updated_at")


class ConfigStore:
    """Load and update ``config.json``. Unknown extra fields are preserved."""

    def __init__(
        self,
        store: JsonStore,
        path: Path | None = None,
        *,
        clock: Clock = _local_now,
    ) -> None:
        self._store = store
        self._path = path if path is not None else storage_path(CONFIG_FILENAME)
        self._clock = clock

    @property
    def path(self) -> Path:
        return self._path

    def _default(self) -> JsonValue:
        return default_config_dict(self._clock())

    def load(self) -> SystemConfig:
        """Return the config, creating the defaults file on first run."""
        data = self._store.load(
            self._path, default_factory=self._default, validate=validate_config
        )
        return SystemConfig.from_dict(require_object(data, "config"))

    def update(self, **changes: JsonValue) -> SystemConfig:
        """Change editable fields; ``config_id`` stays and ``updated_at`` is refreshed.

        Raises ``ValueError`` for unknown or non-editable field names and
        ``StorageValidationError`` for invalid values (the file is left untouched).
        """
        forbidden = sorted(set(changes) - EDITABLE_FIELDS)
        if forbidden:
            raise ValueError(f"fields cannot be changed: {forbidden}")

        def apply(current: JsonValue) -> JsonValue:
            if not isinstance(current, dict):
                violation("config: root must be an object", StorageErrorCode.SHAPE)
            merged: dict[str, JsonValue] = dict(current)
            merged.update(changes)
            merged["updated_at"] = format_timestamp(self._clock())
            return merged

        updated = self._store.update(
            self._path,
            apply,
            default_factory=self._default,
            validate=validate_config,
        )
        return SystemConfig.from_dict(require_object(updated, "config"))

    def save(self, config: SystemConfig) -> SystemConfig:
        """Persist ``config``. Its ``config_id`` must equal the stored one."""
        current = self.load()
        if config.config_id != current.config_id:
            raise StorageValidationError(
                StorageErrorCode.SCHEMA_INVALID,
                self._path,
                "config.config_id: must not change",
            )
        changes = config.to_dict()
        for key in ("config_id", "updated_at"):
            del changes[key]
        return self.update(**changes)
