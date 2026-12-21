"""Unit tests for SafetyRuleStore and PA03 safety rule validation."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from ezcli.domain.models import SafetyLevel, SafetyRule
from ezcli.safety import DEFAULT_SAFETY_RULES, SafetyRuleStore
from ezcli.safety.rules import rule_to_dict
from ezcli.storage import (
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    StorageWriteError,
)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(autouse=True)
def _isolate_data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("EZCLI_DATA_DIR", str(tmp_path / "data"))


def _load_default_fixture() -> list[dict[str, Any]]:
    data: Any = json.loads(
        (FIXTURES_DIR / "safety_rules_default.json").read_text(encoding="utf-8")
    )
    assert isinstance(data, list)
    return data


def _write_sudo_history(path: Path) -> None:
    data: Any = json.loads(
        (FIXTURES_DIR / "storage" / "valid" / "history.json").read_text(
            encoding="utf-8"
        )
    )
    assert isinstance(data, list)
    path.write_text(json.dumps([data[1]]), encoding="utf-8")


def test_default_rules_match_hanh_01_fixture() -> None:
    expected = _load_default_fixture()
    actual = [rule_to_dict(rule) for rule in DEFAULT_SAFETY_RULES]
    assert actual == expected


def test_store_initializes_defaults_when_missing(tmp_path: Path) -> None:
    path = tmp_path / "safety_rules.json"
    store = SafetyRuleStore(path=path)

    loaded = store.ensure_defaults()

    assert path.exists()
    assert loaded == list(DEFAULT_SAFETY_RULES)
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    assert on_disk == _load_default_fixture()


def test_store_load_returns_defaults_without_creating_missing_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "safety_rules.json"
    store = SafetyRuleStore(path=path)

    loaded = store.load()

    assert not path.exists()
    assert loaded == list(DEFAULT_SAFETY_RULES)


def test_store_round_trip_save_and_load(tmp_path: Path) -> None:
    path = tmp_path / "safety_rules.json"
    store = SafetyRuleStore(path=path)
    custom = SafetyRule(
        rule_id="3c4d5e6f-3001-4a00-8b00-000000000001",
        rule_name="warn_custom_curl",
        pattern=r"\bcurl\b",
        level=SafetyLevel.WARNING,
        description="Cảnh báo gọi curl.",
        is_enabled=True,
        created_at=datetime.fromisoformat("2026-12-20T00:00:00+07:00"),
    )

    store.save([*DEFAULT_SAFETY_RULES, custom])
    loaded = store.load()

    assert len(loaded) == len(DEFAULT_SAFETY_RULES) + 1
    assert loaded[-1] == custom


def test_store_preserves_malformed_json_and_blocks_overwrite(tmp_path: Path) -> None:
    path = tmp_path / "safety_rules.json"
    raw = '[{"rule_id": "broken"'
    path.write_text(raw, encoding="utf-8")
    store = SafetyRuleStore(path=path)

    with pytest.raises(StorageReadError) as exc_info:
        store.load()

    assert exc_info.value.code is StorageErrorCode.JSON_MALFORMED
    assert path.read_text(encoding="utf-8") == raw

    with pytest.raises(StorageWriteError) as write_exc:
        store.save(DEFAULT_SAFETY_RULES)

    assert write_exc.value.code is StorageErrorCode.WRITE_BLOCKED_CORRUPT
    assert path.read_text(encoding="utf-8") == raw


def test_store_blocks_overwrite_of_malformed_json_with_fresh_instance(
    tmp_path: Path,
) -> None:
    path = tmp_path / "safety_rules.json"
    raw = "{broken json"
    path.write_text(raw, encoding="utf-8")
    store = SafetyRuleStore(path=path)

    with pytest.raises(StorageWriteError) as exc_info:
        store.save(DEFAULT_SAFETY_RULES)

    assert exc_info.value.code is StorageErrorCode.WRITE_BLOCKED_CORRUPT
    assert path.read_text(encoding="utf-8") == raw


def test_store_rejects_disabling_default_blocked_rule(tmp_path: Path) -> None:
    path = tmp_path / "safety_rules.json"
    store = SafetyRuleStore(path=path)
    store.ensure_defaults()
    original = path.read_text(encoding="utf-8")

    tampered = [
        replace(DEFAULT_SAFETY_RULES[0], is_enabled=False),
        *DEFAULT_SAFETY_RULES[1:],
    ]

    with pytest.raises(StorageValidationError) as exc_info:
        store.save(tampered)

    assert exc_info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert path.read_text(encoding="utf-8") == original


@pytest.mark.parametrize("mutation", ["remove", "downgrade"])
def test_store_rejects_removing_or_downgrading_default_blocked_rule(
    tmp_path: Path,
    mutation: str,
) -> None:
    path = tmp_path / "safety_rules.json"
    store = SafetyRuleStore(path=path)
    rules = store.ensure_defaults()
    original = path.read_text(encoding="utf-8")

    required_rule = next(rule for rule in rules if rule.level is SafetyLevel.BLOCKED)
    if mutation == "remove":
        tampered = [rule for rule in rules if rule.rule_id != required_rule.rule_id]
    else:
        tampered = [
            replace(rule, level=SafetyLevel.WARNING)
            if rule.rule_id == required_rule.rule_id
            else rule
            for rule in rules
        ]

    with pytest.raises(StorageValidationError) as exc_info:
        store.save(tampered)

    assert exc_info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert path.read_text(encoding="utf-8") == original


def test_store_cannot_remove_a_rule_referenced_by_history(tmp_path: Path) -> None:
    history_path = tmp_path / "history.json"
    _write_sudo_history(history_path)
    store = SafetyRuleStore(
        path=tmp_path / "safety_rules.json",
        history_path=history_path,
    )
    referenced_rule = next(
        rule for rule in DEFAULT_SAFETY_RULES if rule.rule_name == "warn_sudo_privilege"
    )
    proposed = [
        rule for rule in DEFAULT_SAFETY_RULES if rule.rule_id != referenced_rule.rule_id
    ]

    with pytest.raises(StorageValidationError) as exc_info:
        store.save(proposed)

    assert exc_info.value.code is StorageErrorCode.FK_MISSING
    assert not store.path.exists()


def test_store_can_disable_a_rule_referenced_by_history(tmp_path: Path) -> None:
    history_path = tmp_path / "history.json"
    _write_sudo_history(history_path)
    store = SafetyRuleStore(
        path=tmp_path / "safety_rules.json",
        history_path=history_path,
    )
    referenced_rule = next(
        rule for rule in DEFAULT_SAFETY_RULES if rule.rule_name == "warn_sudo_privilege"
    )
    proposed = [
        replace(rule, is_enabled=False)
        if rule.rule_id == referenced_rule.rule_id
        else rule
        for rule in DEFAULT_SAFETY_RULES
    ]

    store.save(proposed)

    disabled = next(
        rule for rule in store.load() if rule.rule_id == referenced_rule.rule_id
    )
    assert disabled.is_enabled is False


@pytest.mark.parametrize(
    ("mutator", "expected_code"),
    [
        (lambda rules: rules[0].pop("description"), StorageErrorCode.SCHEMA_INVALID),
        (
            lambda rules: rules[1].update({"rule_id": rules[0]["rule_id"]}),
            StorageErrorCode.DUPLICATE_PK,
        ),
        (
            lambda rules: rules[1].update({"rule_name": rules[0]["rule_name"]}),
            StorageErrorCode.UNIQUE_VIOLATION,
        ),
        (
            lambda rules: rules[0].update({"pattern": "[unclosed"}),
            StorageErrorCode.SCHEMA_INVALID,
        ),
        (
            lambda rules: rules[0].update({"level": "safe"}),
            StorageErrorCode.SCHEMA_INVALID,
        ),
        (
            lambda rules: rules[0].update({"created_at": "2026-11-20T08:00:00"}),
            StorageErrorCode.SCHEMA_INVALID,
        ),
    ],
)
def test_store_rejects_invalid_rule_schema(
    tmp_path: Path,
    mutator: Any,
    expected_code: StorageErrorCode,
) -> None:
    path = tmp_path / "safety_rules.json"
    payload = _load_default_fixture()
    mutator(payload)
    raw = json.dumps(payload, ensure_ascii=False)
    path.write_text(raw, encoding="utf-8")
    store = SafetyRuleStore(path=path)

    with pytest.raises(StorageValidationError) as exc_info:
        store.load()

    assert exc_info.value.code is expected_code
    assert path.read_text(encoding="utf-8") == raw


def test_save_validates_catalog_before_reading_history(tmp_path: Path) -> None:
    history_path = tmp_path / "history.json"
    history_path.write_text("[", encoding="utf-8")
    path = tmp_path / "safety_rules.json"
    store = SafetyRuleStore(path, history_path=history_path)

    with pytest.raises(StorageValidationError) as info:
        store.save([])

    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert history_path.read_text(encoding="utf-8") == "["
    assert not path.exists()
