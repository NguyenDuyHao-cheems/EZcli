"""JSON storage layer (HA-02). See ``storage_contract.md``."""

from ezcli.storage.config_store import ConfigStore, SystemConfig, validate_config
from ezcli.storage.errors import (
    SchemaViolation,
    StorageError,
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    StorageWriteError,
)
from ezcli.storage.history_mapping import (
    HistoryEntryView,
    build_history_record,
    record_to_entry,
)
from ezcli.storage.history_recorder import HistoryRecorder, create_history_recorder
from ezcli.storage.history_service import HistoryService, create_history_service
from ezcli.storage.history_store import (
    HistoryRecord,
    HistoryStore,
    RuleMatchRecord,
    migrate_history,
    validate_history,
)
from ezcli.storage.json_store import JsonStore, JsonValue
from ezcli.storage.paths import config_dir, data_dir, storage_path

__all__ = [
    "ConfigStore",
    "HistoryEntryView",
    "HistoryRecord",
    "HistoryRecorder",
    "HistoryService",
    "HistoryStore",
    "JsonStore",
    "JsonValue",
    "RuleMatchRecord",
    "SchemaViolation",
    "StorageError",
    "StorageErrorCode",
    "StorageReadError",
    "StorageValidationError",
    "StorageWriteError",
    "SystemConfig",
    "build_history_record",
    "config_dir",
    "create_history_recorder",
    "create_history_service",
    "data_dir",
    "migrate_history",
    "record_to_entry",
    "storage_path",
    "validate_config",
    "validate_history",
]
