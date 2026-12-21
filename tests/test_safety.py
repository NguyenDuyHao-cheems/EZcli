"""Tests for command safety classification."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from ezcli.domain.models import ExecutionStatus, SafetyLevel
from ezcli.execution import execute_command
from ezcli.safety import DEFAULT_SAFETY_RULES, SafetyRuleStore, check_command
from ezcli.storage import StorageReadError

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(autouse=True)
def _isolate_config_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep default SafetyRuleStore reads isolated from the user's home directory."""
    monkeypatch.setenv("EZCLI_CONFIG_DIR", str(tmp_path / "config"))


def test_safe_command() -> None:
    result = check_command("ls -la")

    assert result.level == SafetyLevel.SAFE
    assert result.matched_rules == ()


def test_first_check_persists_default_rules(tmp_path: Path) -> None:
    path = tmp_path / "safety_rules.json"

    result = check_command("ls -la", store=SafetyRuleStore(path=path))

    assert result.level == SafetyLevel.SAFE
    assert path.exists()
    assert json.loads(path.read_text(encoding="utf-8")) == json.loads(
        (FIXTURES_DIR / "safety_rules_default.json").read_text(encoding="utf-8")
    )


def test_empty_command_is_blocked() -> None:
    result = check_command("   ")

    assert result.level == SafetyLevel.BLOCKED
    assert result.matched_rules == ()


def test_recursive_forced_delete_is_blocked() -> None:
    result = check_command("rm -rf /tmp/example")

    assert result.level == SafetyLevel.BLOCKED
    assert [m.rule_name for m in result.matched_rules] == ["block_rm_rf"]


def test_shutdown_is_blocked() -> None:
    result = check_command("shutdown now")

    assert result.level == SafetyLevel.BLOCKED
    assert [m.rule_name for m in result.matched_rules] == ["block_system_power"]


def test_sudo_command_warns() -> None:
    result = check_command("sudo apt update")

    assert result.level == SafetyLevel.WARNING
    assert [m.rule_name for m in result.matched_rules] == ["warn_sudo_privilege"]


def test_all_safety_cases_fixture_with_real_checker() -> None:
    cases: list[dict[str, Any]] = json.loads(
        (FIXTURES_DIR / "safety_cases.json").read_text(encoding="utf-8")
    )
    fixed_now = datetime.fromisoformat("2026-12-20T00:50:00+07:00")

    for case in cases:
        result = check_command(
            str(case["command"]),
            rules=DEFAULT_SAFETY_RULES,
            now=fixed_now,
        )
        assert result.level.value == case["expected_level"], case["id"]
        assert [m.rule_name for m in result.matched_rules] == case[
            "expected_rule_names"
        ], case["id"]
        for match in result.matched_rules:
            assert match.evaluated_at == fixed_now
            assert match.matched_text


def test_disabled_warning_rule_is_skipped() -> None:
    rules = [
        replace(rule, is_enabled=False)
        if rule.rule_name == "warn_sudo_privilege"
        else rule
        for rule in DEFAULT_SAFETY_RULES
    ]

    result = check_command("sudo apt update", rules=rules)

    assert result.level == SafetyLevel.SAFE
    assert result.matched_rules == ()


def test_corrupt_rules_file_raises_instead_of_returning_safe(tmp_path: Path) -> None:
    path = tmp_path / "safety_rules.json"
    path.write_text("{broken json", encoding="utf-8")
    store = SafetyRuleStore(path=path)

    with pytest.raises(StorageReadError):
        check_command("rm -rf /", store=store)


def test_execute_command_blocks_split_rm_rf_without_running_bash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    def _fail_run(*args: Any, **kwargs: Any) -> Any:
        nonlocal called
        called = True
        raise AssertionError("subprocess.run must not be called for blocked commands")

    monkeypatch.setattr(subprocess, "run", _fail_run)

    result = execute_command("rm -r -f /tmp/example", confirmed=True)

    assert not called
    assert result.status == ExecutionStatus.BLOCKED
    assert result.safety.level == SafetyLevel.BLOCKED
    assert [m.rule_name for m in result.safety.matched_rules] == ["block_rm_rf"]
