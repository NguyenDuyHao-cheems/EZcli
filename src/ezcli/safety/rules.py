"""Default safety rule catalog and PA03 schema validator."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from typing import Final

from ezcli.domain.models import SafetyLevel, SafetyRule
from ezcli.storage.errors import StorageErrorCode
from ezcli.storage.json_store import JsonValue
from ezcli.storage.validation import (
    is_uuid4,
    parse_timestamp,
    require_array,
    require_keys,
    violation,
)

SAFETY_RULES_FILENAME: Final = "safety_rules.json"
SAFETY_RULE_KEYS: Final = (
    "rule_id",
    "rule_name",
    "pattern",
    "level",
    "description",
    "is_enabled",
    "created_at",
)
_RULE_NAME_PATTERN: Final = re.compile(r"^[a-z0-9_]{1,100}$")
_VALID_LEVELS: Final = frozenset({SafetyLevel.BLOCKED.value, SafetyLevel.WARNING.value})
_DEFAULT_CREATED_AT: Final = datetime.fromisoformat("2026-11-20T08:00:00+07:00")

DEFAULT_SAFETY_RULES: Final[tuple[SafetyRule, ...]] = (
    SafetyRule(
        rule_id="1a2b3c4d-1001-4a00-8b00-000000000001",
        rule_name="block_rm_rf",
        pattern=(
            r"\brm(?=\s)"
            r"(?=[^;&|\n]*\s(?:-[a-z]*r[a-z]*|--recursive)(?=\s|$|[;&|]))"
            r"(?=[^;&|\n]*\s(?:-[a-z]*f[a-z]*|--force)(?=\s|$|[;&|]))"
            r"[^;&|\n]+"
        ),
        level=SafetyLevel.BLOCKED,
        description=(
            "Lệnh xóa đệ quy cưỡng chế (rm -rf) có thể phá hủy dữ liệu hoặc hệ thống."
        ),
        is_enabled=True,
        created_at=_DEFAULT_CREATED_AT,
    ),
    SafetyRule(
        rule_id="1a2b3c4d-1002-4a00-8b00-000000000002",
        rule_name="block_mkfs",
        pattern=r"\bmkfs(?:\.\w+)?\b",
        level=SafetyLevel.BLOCKED,
        description=(
            "Lệnh định dạng phân vùng (mkfs) sẽ xóa toàn bộ dữ liệu trên ổ đĩa."
        ),
        is_enabled=True,
        created_at=_DEFAULT_CREATED_AT,
    ),
    SafetyRule(
        rule_id="1a2b3c4d-1003-4a00-8b00-000000000003",
        rule_name="block_device_overwrite",
        pattern=(
            r"\bdd\s+[^;\n]*\bof=/dev/"
            r"|>\s*/dev/(?:sd[a-z]\d*|nvme\d+n\d+(?:p\d+)?|hd[a-z]\d*|vd[a-z]\d*)\b"
        ),
        level=SafetyLevel.BLOCKED,
        description=(
            "Lệnh ghi trực tiếp vào thiết bị khối (/dev/...) có thể làm hỏng ổ đĩa."
        ),
        is_enabled=True,
        created_at=_DEFAULT_CREATED_AT,
    ),
    SafetyRule(
        rule_id="1a2b3c4d-1004-4a00-8b00-000000000004",
        rule_name="block_system_power",
        pattern=r"\b(?:shutdown|reboot|poweroff)\b",
        level=SafetyLevel.BLOCKED,
        description=(
            "Lệnh tắt hoặc khởi động lại hệ thống "
            "không được phép chạy tự động qua EZcli."
        ),
        is_enabled=True,
        created_at=_DEFAULT_CREATED_AT,
    ),
    SafetyRule(
        rule_id="9b2d4e6f-1234-4abc-8def-102030405060",
        rule_name="warn_sudo_privilege",
        pattern=r"\bsudo\b",
        level=SafetyLevel.WARNING,
        description="Lệnh yêu cầu quyền quản trị cao (sudo).",
        is_enabled=True,
        created_at=_DEFAULT_CREATED_AT,
    ),
    SafetyRule(
        rule_id="2b3c4d5e-2001-4a00-8b00-000000000001",
        rule_name="warn_chmod_recursive",
        pattern=(
            r"\bchmod(?=\s)[^;&|\n]*\s"
            r"(?:(?-i:-[a-zA-Z]*R[a-zA-Z]*)|--recursive)(?=\s|$|[;&|])"
        ),
        level=SafetyLevel.WARNING,
        description=(
            "Thay đổi quyền truy cập đệ quy (chmod -R) có thể ảnh hưởng nhiều tệp tin."
        ),
        is_enabled=True,
        created_at=_DEFAULT_CREATED_AT,
    ),
    SafetyRule(
        rule_id="2b3c4d5e-2002-4a00-8b00-000000000002",
        rule_name="warn_chmod_world_writable",
        pattern=r"\bchmod\s+(?:-[^\s;]+\s+)*(?:0?777|a\+rwx)\b",
        level=SafetyLevel.WARNING,
        description=(
            "Cấp toàn quyền đọc/ghi/thực thi (chmod 777 / a+rwx) gây rủi ro bảo mật."
        ),
        is_enabled=True,
        created_at=_DEFAULT_CREATED_AT,
    ),
    SafetyRule(
        rule_id="2b3c4d5e-2003-4a00-8b00-000000000003",
        rule_name="warn_chown_recursive",
        pattern=(
            r"\bchown(?=\s)[^;&|\n]*\s"
            r"(?:(?-i:-[a-zA-Z]*R[a-zA-Z]*)|--recursive)(?=\s|$|[;&|])"
        ),
        level=SafetyLevel.WARNING,
        description=(
            "Thay đổi chủ sở hữu đệ quy (chown -R) có thể ảnh hưởng nhiều tệp tin."
        ),
        is_enabled=True,
        created_at=_DEFAULT_CREATED_AT,
    ),
    SafetyRule(
        rule_id="2b3c4d5e-2004-4a00-8b00-000000000004",
        rule_name="warn_sensitive_path_write",
        pattern=(
            r">\s*/(?:etc|usr|boot|proc|sys)(?:/|\s|$)"
            r"|>\s*/dev/(?!null\b|stdout\b|stderr\b|zero\b)\S+"
        ),
        level=SafetyLevel.WARNING,
        description="Lệnh ghi trực tiếp vào đường dẫn hệ thống nhạy cảm.",
        is_enabled=True,
        created_at=_DEFAULT_CREATED_AT,
    ),
)

DEFAULT_BLOCKED_RULE_IDS: Final[frozenset[str]] = frozenset(
    rule.rule_id for rule in DEFAULT_SAFETY_RULES if rule.level is SafetyLevel.BLOCKED
)


def safety_rule_to_dict(rule: SafetyRule) -> dict[str, JsonValue]:
    """Serialize a SafetyRule to its PA03 JSON object."""
    if rule.created_at.tzinfo is None:
        raise ValueError("SafetyRule.created_at must be timezone-aware")
    return {
        "rule_id": rule.rule_id,
        "rule_name": rule.rule_name,
        "pattern": rule.pattern,
        "level": rule.level.value,
        "description": rule.description,
        "is_enabled": rule.is_enabled,
        "created_at": rule.created_at.isoformat(),
    }


def safety_rule_from_dict(data: Mapping[str, object]) -> SafetyRule:
    """Build a SafetyRule from a dict that already passed validation."""
    return SafetyRule(
        rule_id=str(data["rule_id"]),
        rule_name=str(data["rule_name"]),
        pattern=str(data["pattern"]),
        level=SafetyLevel(str(data["level"])),
        description=str(data["description"]),
        is_enabled=data["is_enabled"] is True,
        created_at=parse_timestamp(data["created_at"], "safety_rule.created_at"),
    )


def default_safety_rules_list() -> list[JsonValue]:
    """Return first-run default rules serialized as a JSON array."""
    return [safety_rule_to_dict(rule) for rule in DEFAULT_SAFETY_RULES]


def validate_safety_rules(data: JsonValue) -> None:
    """Validate a safety_rules.json payload against the PA03/HANH-01 schema."""
    items = require_array(data, SAFETY_RULES_FILENAME)
    seen_ids: set[str] = set()
    seen_names: set[str] = set()

    for index, item in enumerate(items):
        where = f"{SAFETY_RULES_FILENAME}[{index}]"
        if not isinstance(item, dict):
            violation(f"{where}: must be an object")
        require_keys(item, SAFETY_RULE_KEYS, where)

        rule_id = item["rule_id"]
        if not is_uuid4(rule_id) or not isinstance(rule_id, str):
            violation(f"{where}.rule_id: must be a canonical lowercase UUID v4")
        if rule_id in seen_ids:
            violation(
                f"{where}.rule_id: duplicate rule_id {rule_id!r}",
                StorageErrorCode.DUPLICATE_PK,
            )
        seen_ids.add(rule_id)

        rule_name = item["rule_name"]
        if not isinstance(rule_name, str) or not _RULE_NAME_PATTERN.fullmatch(
            rule_name
        ):
            violation(f"{where}.rule_name: must match ^[a-z0-9_]{{1,100}}$")
        if rule_name in seen_names:
            violation(
                f"{where}.rule_name: duplicate rule_name {rule_name!r}",
                StorageErrorCode.UNIQUE_VIOLATION,
            )
        seen_names.add(rule_name)

        pattern = item["pattern"]
        if not isinstance(pattern, str) or not pattern:
            violation(f"{where}.pattern: must be a non-empty regex string")
        try:
            re.compile(pattern, flags=re.IGNORECASE)
        except re.error as ex:
            violation(f"{where}.pattern: invalid regex: {ex}")

        level = item["level"]
        if not isinstance(level, str) or level not in _VALID_LEVELS:
            violation(f"{where}.level: must be 'blocked' or 'warning'")

        description = item["description"]
        if not isinstance(description, str) or not description.strip():
            violation(f"{where}.description: must be a non-empty string")

        is_enabled = item["is_enabled"]
        if not isinstance(is_enabled, bool):
            violation(f"{where}.is_enabled: must be a boolean")
        if rule_id in DEFAULT_BLOCKED_RULE_IDS and (
            level != SafetyLevel.BLOCKED.value or not is_enabled
        ):
            violation(
                f"{where}: default blocked rule {rule_name!r} "
                "must stay blocked and enabled"
            )

        parse_timestamp(item["created_at"], f"{where}.created_at")
