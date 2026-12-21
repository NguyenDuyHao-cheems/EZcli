"""Rule-based safety checks for Bash commands."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import datetime

from ezcli.domain.models import RuleMatch, SafetyLevel, SafetyResult, SafetyRule
from ezcli.safety.alias_service import AliasService, validate_bash_syntax
from ezcli.safety.aliases import (
    ALIASES_FILENAME,
    RESERVED_LINUX_COMMANDS,
    AliasAlreadyExistsError,
    AliasConfirmation,
    AliasConfirmationStaleError,
    AliasError,
    AliasNotFoundError,
    AliasStore,
    AliasValidationError,
    validate_alias_name,
    validate_aliases,
)
from ezcli.safety.rules import (
    DEFAULT_BLOCKED_RULE_IDS,
    DEFAULT_SAFETY_RULES,
    SAFETY_RULES_FILENAME,
    validate_safety_rules,
)
from ezcli.safety.store import SafetyRuleStore

__all__ = [
    "DEFAULT_BLOCKED_RULE_IDS",
    "DEFAULT_SAFETY_RULES",
    "SAFETY_RULES_FILENAME",
    "ALIASES_FILENAME",
    "RESERVED_LINUX_COMMANDS",
    "AliasError",
    "AliasAlreadyExistsError",
    "AliasConfirmation",
    "AliasConfirmationStaleError",
    "AliasNotFoundError",
    "AliasStore",
    "AliasService",
    "AliasValidationError",
    "SafetyRuleStore",
    "check_command",
    "validate_alias_name",
    "validate_aliases",
    "validate_bash_syntax",
    "validate_safety_rules",
]


def _make_match(
    rule: SafetyRule,
    matched_text: str,
    evaluated_at: datetime,
) -> RuleMatch:
    return RuleMatch(
        rule_id=rule.rule_id,
        rule_name=rule.rule_name,
        level=rule.level,
        description=rule.description,
        matched_text=matched_text,
        evaluated_at=evaluated_at,
    )


def check_command(
    command: str,
    rules: Sequence[SafetyRule] | None = None,
    *,
    store: SafetyRuleStore | None = None,
    now: datetime | None = None,
) -> SafetyResult:
    """Classify a command using configured rule-based pattern matching.

    When ``rules`` is ``None``, rules are loaded from ``store`` (or the default
    ``SafetyRuleStore``). Storage errors propagate so callers never treat a
    corrupt or unreadable rule file as safe.
    """
    normalized = command.strip()

    if not normalized:
        return SafetyResult(
            level=SafetyLevel.BLOCKED,
            reasons=("Empty commands cannot be executed.",),
            matched_rules=(),
        )

    active_rules: Sequence[SafetyRule]
    if rules is not None:
        active_rules = rules
    else:
        rule_store = store if store is not None else SafetyRuleStore()
        active_rules = rule_store.ensure_defaults()

    evaluated_at = now if now is not None else datetime.now().astimezone()

    for rule in active_rules:
        if not rule.is_enabled or rule.level is not SafetyLevel.BLOCKED:
            continue
        match = re.search(rule.pattern, normalized, flags=re.IGNORECASE)
        if match is not None:
            return SafetyResult(
                level=SafetyLevel.BLOCKED,
                reasons=(rule.description,),
                matched_rules=(_make_match(rule, match.group(0), evaluated_at),),
            )

    matched_warnings: list[RuleMatch] = []
    for rule in active_rules:
        if not rule.is_enabled or rule.level is not SafetyLevel.WARNING:
            continue
        match = re.search(rule.pattern, normalized, flags=re.IGNORECASE)
        if match is not None:
            matched_warnings.append(_make_match(rule, match.group(0), evaluated_at))

    if matched_warnings:
        return SafetyResult(
            level=SafetyLevel.WARNING,
            reasons=tuple(item.description for item in matched_warnings),
            matched_rules=tuple(matched_warnings),
        )

    return SafetyResult(level=SafetyLevel.SAFE, reasons=(), matched_rules=())
