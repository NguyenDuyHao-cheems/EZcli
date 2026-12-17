"""JSON storage layer. See ``storage_contract.md``."""

from ezcli.storage.config_store import ConfigStore, SystemConfig, validate_config
from ezcli.storage.errors import (
    SchemaViolation,
    StorageError,
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    StorageWriteError,
)
from ezcli.storage.json_store import JsonStore, JsonValue
from ezcli.storage.paths import config_dir, data_dir, storage_path

__all__ = [
    "ConfigStore",
    "JsonStore",
    "JsonValue",
    "SchemaViolation",
    "StorageError",
    "StorageErrorCode",
    "StorageReadError",
    "StorageValidationError",
    "StorageWriteError",
    "SystemConfig",
    "config_dir",
    "data_dir",
    "storage_path",
    "validate_config",
]
