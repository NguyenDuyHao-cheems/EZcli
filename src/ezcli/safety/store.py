"""JSON-backed repository for safety_rules.json."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ezcli.domain.models import SafetyRule
from ezcli.safety.rules import (
    DEFAULT_SAFETY_RULES,
    SAFETY_RULES_FILENAME,
    default_safety_rules_data,
    rule_from_dict,
    rule_to_dict,
    validate_safety_rules,
)
from ezcli.storage.errors import StorageErrorCode, StorageValidationError
from ezcli.storage.history_store import HISTORY_FILENAME, HistoryStore
from ezcli.storage.json_store import JsonStore, JsonValue
from ezcli.storage.paths import storage_path


class SafetyRuleStore:
    """Load and persist safety rules via the shared atomic JsonStore."""

    def __init__(
        self,
        path: Path | None = None,
        json_store: JsonStore | None = None,
        *,
        history_path: Path | None = None,
    ) -> None:
        self.path = (
            Path(path) if path is not None else storage_path(SAFETY_RULES_FILENAME)
        )
        self._history_path = (
            Path(history_path)
            if history_path is not None
            else storage_path(HISTORY_FILENAME)
        )
        self._json_store = json_store if json_store is not None else JsonStore()

    def ensure_defaults(self) -> list[SafetyRule]:
        """Load rules, initializing safety_rules.json from defaults if missing."""
        raw = self._json_store.load(
            self.path,
            default_factory=default_safety_rules_data,
            validate=validate_safety_rules,
        )
        assert isinstance(raw, list)
        return [rule_from_dict(item) for item in raw if isinstance(item, dict)]

    def load(self) -> list[SafetyRule]:
        """Read and validate safety rules without writing when missing.

        If ``safety_rules.json`` does not exist yet, return ``DEFAULT_SAFETY_RULES``
        in memory so read-only checks never create files implicitly. If the file
        exists and is corrupt or invalid, ``JsonStore`` raises a ``StorageError``
        and leaves the file intact.
        """
        if not self.path.exists():
            return list(DEFAULT_SAFETY_RULES)
        raw = self._json_store.load(
            self.path,
            default_factory=default_safety_rules_data,
            validate=validate_safety_rules,
        )
        assert isinstance(raw, list)
        return [rule_from_dict(item) for item in raw if isinstance(item, dict)]

    def save(self, rules: Sequence[SafetyRule]) -> None:
        """Validate and atomically write safety rules to disk."""
        payload: list[JsonValue] = [rule_to_dict(rule) for rule in rules]
        self._json_store.validate_for_write(
            self.path, payload, validate=validate_safety_rules
        )
        referenced_ids = self._history_rule_ids()
        provided_ids = {rule.rule_id for rule in rules}
        missing_ids = referenced_ids - provided_ids
        if missing_ids:
            raise StorageValidationError(
                StorageErrorCode.FK_MISSING,
                self.path,
                "cannot remove safety rules referenced by history: "
                + ", ".join(sorted(missing_ids)),
            )

        self._json_store.write(
            self.path,
            payload,
            validate=validate_safety_rules,
        )

    def _history_rule_ids(self) -> set[str]:
        if not self._history_path.exists():
            return set()
        history = HistoryStore(self._json_store, self._history_path)
        return {
            match.rule_id for record in history.load() for match in record.matched_rules
        }
