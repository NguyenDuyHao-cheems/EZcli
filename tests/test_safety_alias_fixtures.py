"""Validate HANH-01 safety and alias contract fixtures."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

RULE_NAME_PATTERN = re.compile(r"^[a-z0-9_]{1,100}$")
ALIAS_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,50}$")

RESERVED_LINUX_COMMANDS = frozenset(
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


def _load_json(filename: str) -> Any:
    return json.loads((FIXTURES_DIR / filename).read_text(encoding="utf-8"))


def _assert_uuid_v4(value: object) -> None:
    assert isinstance(value, str)
    parsed = UUID(value)
    assert parsed.version == 4
    assert str(parsed) == value.lower()


def _parse_tz_datetime(value: object) -> datetime:
    assert isinstance(value, str)
    parsed = datetime.fromisoformat(value)
    assert parsed.tzinfo is not None
    return parsed


def _evaluate_reference_safety(
    command: str,
    rules: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    """Pure-regex reference evaluator matching HANH-01 contract (never executes)."""
    normalized = command.strip()
    if not normalized:
        return ("blocked", [])

    for rule in rules:
        if rule["is_enabled"] and rule["level"] == "blocked":
            if re.search(rule["pattern"], normalized, flags=re.IGNORECASE):
                return ("blocked", [str(rule["rule_name"])])

    matched_warnings = [
        str(rule["rule_name"])
        for rule in rules
        if rule["is_enabled"]
        and rule["level"] == "warning"
        and re.search(rule["pattern"], normalized, flags=re.IGNORECASE)
    ]
    if matched_warnings:
        return ("warning", matched_warnings)

    return ("safe", [])


def _validate_reference_alias(alias_name: str, command: str) -> tuple[bool, str | None]:
    """Reference BR-05 validator matching HANH-01 contract."""
    if not alias_name.strip():
        return (False, "EMPTY_ALIAS_NAME")
    if not ALIAS_NAME_PATTERN.fullmatch(alias_name):
        return (False, "INVALID_ALIAS_NAME")
    if alias_name in RESERVED_LINUX_COMMANDS:
        return (False, "RESERVED_COMMAND_NAME")
    if not command.strip():
        return (False, "EMPTY_ALIAS_COMMAND")
    return (True, None)


def test_default_safety_rules_fixture_matches_pa03_schema() -> None:
    rules = _load_json("safety_rules_default.json")
    assert isinstance(rules, list)
    assert len(rules) == 9

    expected_keys = {
        "rule_id",
        "rule_name",
        "pattern",
        "level",
        "description",
        "is_enabled",
        "created_at",
    }
    seen_ids: set[str] = set()
    seen_names: set[str] = set()

    for rule in rules:
        assert isinstance(rule, dict)
        assert set(rule.keys()) == expected_keys
        _assert_uuid_v4(rule["rule_id"])
        assert rule["rule_id"] not in seen_ids
        seen_ids.add(rule["rule_id"])

        assert isinstance(rule["rule_name"], str)
        assert RULE_NAME_PATTERN.fullmatch(rule["rule_name"])
        assert rule["rule_name"] not in seen_names
        seen_names.add(rule["rule_name"])

        assert isinstance(rule["pattern"], str)
        re.compile(rule["pattern"], flags=re.IGNORECASE)

        assert rule["level"] in {"blocked", "warning"}
        assert isinstance(rule["description"], str)
        assert rule["description"].strip()
        assert isinstance(rule["is_enabled"], bool)
        if rule["level"] == "blocked":
            assert rule["is_enabled"] is True

        _parse_tz_datetime(rule["created_at"])


def test_safety_cases_fixture_against_default_catalog() -> None:
    rules: list[dict[str, Any]] = _load_json("safety_rules_default.json")
    cases: list[dict[str, Any]] = _load_json("safety_cases.json")
    rule_names = {rule["rule_name"] for rule in rules}

    assert len(cases) >= 15

    for case in cases:
        assert set(case.keys()) == {
            "id",
            "command",
            "expected_level",
            "expected_rule_names",
            "note",
        }
        for expected_rule in case["expected_rule_names"]:
            assert expected_rule in rule_names

        actual_level, actual_rules = _evaluate_reference_safety(
            case["command"],
            rules,
        )
        assert actual_level == case["expected_level"], case["id"]
        assert actual_rules == case["expected_rule_names"], case["id"]


def test_aliases_valid_fixture_matches_pa03_schema() -> None:
    aliases = _load_json("aliases_valid.json")
    assert isinstance(aliases, list)
    assert len(aliases) >= 2

    expected_keys = {
        "alias_id",
        "alias_name",
        "command",
        "description",
        "source_history_id",
        "created_at",
        "updated_at",
    }
    seen_ids: set[str] = set()
    seen_names: set[str] = set()

    for alias in aliases:
        assert isinstance(alias, dict)
        assert set(alias.keys()) == expected_keys
        _assert_uuid_v4(alias["alias_id"])
        assert alias["alias_id"] not in seen_ids
        seen_ids.add(alias["alias_id"])

        assert isinstance(alias["alias_name"], str)
        assert ALIAS_NAME_PATTERN.fullmatch(alias["alias_name"])
        assert alias["alias_name"] not in RESERVED_LINUX_COMMANDS
        assert alias["alias_name"] not in seen_names
        seen_names.add(alias["alias_name"])

        assert isinstance(alias["command"], str)
        assert alias["command"].strip()

        assert alias["description"] is None or isinstance(alias["description"], str)
        if alias["source_history_id"] is not None:
            _assert_uuid_v4(alias["source_history_id"])

        created_at = _parse_tz_datetime(alias["created_at"])
        updated_at = _parse_tz_datetime(alias["updated_at"])
        assert updated_at >= created_at


def test_aliases_malformed_fixture_fails_json_decode() -> None:
    raw = (FIXTURES_DIR / "aliases_malformed.json").read_text(encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        json.loads(raw)


def test_alias_validation_cases_fixture() -> None:
    cases: list[dict[str, Any]] = _load_json("alias_validation_cases.json")
    assert len(cases) >= 10

    for case in cases:
        assert set(case.keys()) == {
            "id",
            "alias_name",
            "command",
            "expected_valid",
            "expected_error_code",
        }
        actual_valid, actual_code = _validate_reference_alias(
            case["alias_name"],
            case["command"],
        )
        assert actual_valid is case["expected_valid"], case["id"]
        assert actual_code == case["expected_error_code"], case["id"]


def test_block_rm_rf_handles_split_long_flags_and_avoids_false_positives() -> None:
    rules: list[dict[str, Any]] = _load_json("safety_rules_default.json")
    rule = next(item for item in rules if item["rule_name"] == "block_rm_rf")
    pattern = re.compile(str(rule["pattern"]), flags=re.IGNORECASE)

    dangerous_variants = [
        "rm -rf /tmp/example",
        "rm -fr /tmp/example",
        "rm -r -f /tmp/example",
        "rm -f -r /tmp/example",
        "rm -R -f /tmp/example",
        "rm --recursive --force /tmp/example",
        "rm -r --force /tmp/example",
        "rm --recursive -f /tmp/example",
        "rm -v -r /tmp/example -f",
    ]
    for command in dangerous_variants:
        match = pattern.search(command)
        assert match is not None, command
        matched_text = match.group(0)
        assert matched_text != "rm", command
        assert "/tmp/example" in matched_text, command

    safe_variants = [
        "rm /tmp/example",
        "rm -r /tmp/my-file",
        "rm -f /tmp/readme",
        "rm --force --verbose /tmp/file",
        "rm -r /tmp/dir && echo -f",
        "rm -r /tmp/dir; ls -f",
    ]
    for command in safe_variants:
        assert pattern.search(command) is None, command


def test_recursive_chmod_chown_avoid_false_positives() -> None:
    rules: list[dict[str, Any]] = _load_json("safety_rules_default.json")
    rules_by_name = {str(item["rule_name"]): item for item in rules}

    chmod_pattern = re.compile(
        str(rules_by_name["warn_chmod_recursive"]["pattern"]),
        flags=re.IGNORECASE,
    )
    assert chmod_pattern.search("chmod -R 755 ./scripts") is not None
    assert chmod_pattern.search("chmod --recursive 755 ./scripts") is not None
    assert chmod_pattern.search("chmod --verbose 644 README.md") is None
    assert chmod_pattern.search("chmod -r notes.txt") is None

    chown_pattern = re.compile(
        str(rules_by_name["warn_chown_recursive"]["pattern"]),
        flags=re.IGNORECASE,
    )
    assert chown_pattern.search("chown -R user:group /var/www") is not None
    assert chown_pattern.search("chown --recursive root:root /var/www") is not None
    assert chown_pattern.search("chown --verbose user:group file") is None
