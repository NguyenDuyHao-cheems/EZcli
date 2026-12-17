#!/usr/bin/env python3
"""Validator tham chiếu cho storage contract EZcli (HA-01, schema v1 = PA03 §4.2).

Mục đích: kiểm chứng fixtures khớp contract. HA-02/HA-03 có thể chuyển các hàm
check_* thành validator của JsonStore; mã lỗi (E_*) là phần thuộc contract.

Chạy:  python tests/validate_fixtures.py [thư_mục_fixtures/storage]
Thoát 0 nếu mọi fixture cho kết quả đúng như kỳ vọng.
"""

import json
import re
import sys
import uuid
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import urlparse

# Parsed JSON of arbitrary shape; validators check the structure themselves.
type Json = Any


class StorageError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code, self.detail = code, detail


def bad(detail: str, code: str = "E_SCHEMA_INVALID") -> NoReturn:
    raise StorageError(code, detail)


# ---------- primitives ----------
def is_uuid4(v: object) -> bool:
    if not isinstance(v, str):
        return False
    try:
        u = uuid.UUID(v)
        return u.version == 4 and str(u) == v
    except (ValueError, AttributeError, TypeError):
        return False


def ts(v: object, where: str) -> datetime:
    if not isinstance(v, str):
        bad(f"{where}: timestamp phải là string")
    try:
        d = datetime.fromisoformat(v)
    except ValueError:
        bad(f"{where}: không phải ISO 8601")
    if d.tzinfo is None:
        bad(f"{where}: thiếu múi giờ")
    return d


def exact_keys(obj: Json, keys: Iterable[str], where: str) -> set[str]:
    if not isinstance(obj, dict):
        bad(f"{where}: phải là object")
    missing, extra = set(keys) - set(obj), set(obj) - set(keys)
    if missing:
        bad(f"{where}: thiếu trường {sorted(missing)}")
    # trường lạ: được giữ nguyên khi migrate, không coi là lỗi ở v1
    return extra


def nonempty_str(obj: Json, k: str, where: str) -> None:
    if not isinstance(obj.get(k), str) or not obj[k].strip():
        bad(f"{where}.{k}: phải là string không rỗng")


def pk(obj: Json, k: str, where: str) -> None:
    if not is_uuid4(obj.get(k)):
        bad(f"{where}.{k}: phải là UUID v4", "E_SCHEMA_INVALID")


def is_int(v: object) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# ---------- per-file checks ----------
def is_http_url(value: object) -> bool:
    """urlparse raises ValueError on inputs such as ``http://[``."""
    if not isinstance(value, str):
        return False
    try:
        u = urlparse(value)
    except ValueError:
        return False
    return u.scheme in ("http", "https") and bool(u.netloc)


def check_config(d: Json) -> None:
    if not isinstance(d, dict):
        raise StorageError("E_SHAPE", "config.json phải là object")
    exact_keys(
        d,
        [
            "config_id",
            "model_name",
            "api_endpoint",
            "timeout_seconds",
            "temperature",
            "default_shell",
            "confirm_execution",
            "max_history_entries",
            "updated_at",
        ],
        "config",
    )
    pk(d, "config_id", "config")
    nonempty_str(d, "model_name", "config")
    if not is_http_url(d["api_endpoint"]):
        bad("config.api_endpoint: URL http(s) không hợp lệ")
    if not is_int(d["timeout_seconds"]) or not 5 <= d["timeout_seconds"] <= 120:
        bad("config.timeout_seconds: số nguyên 5..120")
    t = d["temperature"]
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not 0.0 <= t <= 1.0:
        bad("config.temperature: 0.0..1.0")
    if d["default_shell"] not in ("bash", "zsh", "sh"):
        bad("config.default_shell: bash|zsh|sh")
    if d["confirm_execution"] is not True:
        bad("config.confirm_execution: luôn true")
    if (
        not is_int(d["max_history_entries"])
        or not 1 <= d["max_history_entries"] <= 1000
    ):
        bad("config.max_history_entries: 1..1000")
    ts(d["updated_at"], "config.updated_at")


H_KEYS = [
    "history_id",
    "context_id",
    "config_id",
    "prompt",
    "command",
    "explanation",
    "model_name",
    "safety_level",
    "status",
    "exit_code",
    "stdout",
    "stderr",
    "execution_duration_ms",
    "timestamp",
    "context",
    "matched_rules",
]
CTX_KEYS = [
    "context_id",
    "working_directory",
    "current_shell",
    "os_distribution",
    "git_branch",
    "captured_at",
]
M_KEYS = ["match_id", "history_id", "rule_id", "matched_text", "evaluated_at"]
NOT_RUN = ("pending", "cancelled", "blocked")


def check_history(d: Json) -> None:
    if not isinstance(d, list):
        raise StorageError("E_SHAPE", "history.json phải là mảng")
    seen_h: set[str] = set()
    seen_c: set[str] = set()
    seen_m: set[str] = set()
    for i, e in enumerate(d):
        w = f"history[{i}]"
        exact_keys(e, H_KEYS, w)
        for k in ("history_id", "context_id", "config_id"):
            pk(e, k, w)
        for k in ("prompt", "command", "model_name"):
            nonempty_str(e, k, w)
        if "\n" in e["command"] or "\r" in e["command"]:
            bad(f"{w}.command: chỉ 1 dòng")
        if e["explanation"] is not None and not isinstance(e["explanation"], str):
            bad(f"{w}.explanation: string|null")
        if e["safety_level"] not in ("safe", "warning", "blocked"):
            bad(f"{w}.safety_level: ngoài enum")
        if e["status"] not in ("pending", "success", "failed", "cancelled", "blocked"):
            bad(f"{w}.status: ngoài enum")
        # --- trạng thái chạy
        run = [e["exit_code"], e["stdout"], e["stderr"], e["execution_duration_ms"]]
        if e["status"] in NOT_RUN:
            if any(x is not None for x in run):
                bad(
                    f"{w}: status={e['status']} thì exit_code/stdout/stderr/"
                    "duration phải null"
                )
        else:
            if not is_int(e["exit_code"]) or e["exit_code"] > 255:
                bad(f"{w}.exit_code: int ≤ 255")
            if not isinstance(e["stdout"], str) or not isinstance(e["stderr"], str):
                bad(f'{w}: stdout/stderr phải là string (cho phép "")')
            if not is_int(e["execution_duration_ms"]) or e["execution_duration_ms"] < 0:
                bad(f"{w}.execution_duration_ms: int ≥ 0")
            if e["status"] == "success" and e["exit_code"] != 0:
                bad(f"{w}: success thì exit_code = 0")
            if e["status"] == "failed" and e["exit_code"] == 0:
                bad(f"{w}: failed thì exit_code ≠ 0")
        # --- safety ↔ status ↔ matches
        if (e["safety_level"] == "blocked") != (e["status"] == "blocked"):
            bad(f"{w}: safety_level=blocked ⇔ status=blocked")
        ms = e["matched_rules"]
        if not isinstance(ms, list):
            bad(f"{w}.matched_rules: phải là mảng")
        if e["safety_level"] == "safe" and ms:
            bad(f"{w}: safe thì matched_rules = []")
        if e["safety_level"] == "blocked" and len(ms) != 1:
            bad(f"{w}: blocked chỉ ghi đúng 1 rule")
        # --- context nhúng
        c = e["context"]
        exact_keys(c, CTX_KEYS, f"{w}.context")
        pk(c, "context_id", f"{w}.context")
        if c["context_id"] != e["context_id"]:
            bad(f"{w}: context.context_id ≠ context_id")
        for k in ("working_directory", "current_shell", "os_distribution"):
            nonempty_str(c, k, f"{w}.context")
        if c["git_branch"] is not None and not isinstance(c["git_branch"], str):
            bad(f"{w}.context.git_branch: string|null")
        t_cap, t_rec = (
            ts(c["captured_at"], f"{w}.context.captured_at"),
            ts(e["timestamp"], f"{w}.timestamp"),
        )
        if t_cap > t_rec:  # [đề xuất]
            bad(f"{w}: captured_at ≤ timestamp")
        for j, m in enumerate(ms):
            mw = f"{w}.matched_rules[{j}]"
            exact_keys(m, M_KEYS, mw)
            pk(m, "match_id", mw)
            pk(m, "rule_id", mw)
            if m["history_id"] != e["history_id"]:
                bad(f"{mw}.history_id ≠ history_id")
            nonempty_str(m, "matched_text", mw)
            if m["matched_text"] not in e["command"]:
                bad(f"{mw}.matched_text không nằm trong command")
            ev = ts(m["evaluated_at"], f"{mw}.evaluated_at")
            if not t_cap <= ev <= t_rec:  # [đề xuất]
                bad(f"{mw}: captured_at ≤ evaluated_at ≤ timestamp")
            if m["match_id"] in seen_m:
                bad(f"trùng match_id {m['match_id']}", "E_DUPLICATE_PK")
            seen_m.add(m["match_id"])
        for k, s in (("history_id", seen_h), ("context_id", seen_c)):
            if e[k] in s:
                bad(f"trùng {k} {e[k]}", "E_DUPLICATE_PK")
            s.add(e[k])


# Storage không tự biết rule nào là "mặc định". Code thật nhận danh sách này từ
# catalog của HANH-01 (D12); ở đây dùng id của 2 rule blocked trong fixtures.
FIXTURE_DEFAULT_BLOCKED = frozenset(
    {
        "5d1e7a90-2b4c-4d6e-8f10-a1b2c3d4e5f6",  # block_rm_root
        "6e2f8ba1-3c5d-4e7f-9a21-b2c3d4e5f607",  # block_mkfs
    }
)


def check_rules(
    d: Json, default_blocked: frozenset[str] = FIXTURE_DEFAULT_BLOCKED
) -> None:
    if not isinstance(d, list):
        raise StorageError("E_SHAPE", "safety_rules.json phải là mảng")
    ids: set[str] = set()
    names: set[str] = set()
    for i, r in enumerate(d):
        w = f"rules[{i}]"
        exact_keys(
            r,
            [
                "rule_id",
                "rule_name",
                "pattern",
                "level",
                "description",
                "is_enabled",
                "created_at",
            ],
            w,
        )
        pk(r, "rule_id", w)
        nonempty_str(r, "rule_name", w)
        nonempty_str(r, "description", w)
        nonempty_str(r, "pattern", w)
        if re.search(r"\s", r["rule_name"]):
            bad(f"{w}.rule_name: không khoảng trắng")
        try:
            re.compile(r["pattern"])
        except re.error as ex:
            bad(f"{w}.pattern: regex lỗi ({ex})")
        if r["level"] not in ("warning", "blocked"):
            bad(f"{w}.level: warning|blocked")
        if not isinstance(r["is_enabled"], bool):
            bad(f"{w}.is_enabled: boolean")
        ts(r["created_at"], f"{w}.created_at")
        if r["rule_id"] in default_blocked and r["is_enabled"] is not True:
            bad(f"{w}: rule chặn mặc định phải is_enabled=true")
        if r["rule_id"] in ids:
            bad("trùng rule_id", "E_DUPLICATE_PK")
        if r["rule_name"] in names:
            bad(f"trùng rule_name {r['rule_name']}", "E_UNIQUE_VIOLATION")
        ids.add(r["rule_id"])
        names.add(r["rule_name"])


ALIAS_RE = re.compile(r"^[a-zA-Z0-9_-]{1,50}$")


def check_aliases(d: Json) -> None:
    if not isinstance(d, list):
        raise StorageError("E_SHAPE", "aliases.json phải là mảng")
    ids: set[str] = set()
    names: set[str] = set()
    for i, a in enumerate(d):
        w = f"aliases[{i}]"
        exact_keys(
            a,
            [
                "alias_id",
                "alias_name",
                "command",
                "description",
                "source_history_id",
                "created_at",
                "updated_at",
            ],
            w,
        )
        pk(a, "alias_id", w)
        if not isinstance(a["alias_name"], str) or not ALIAS_RE.fullmatch(
            a["alias_name"]
        ):
            bad(f"{w}.alias_name: 1-50 ký tự [a-zA-Z0-9_-]")
        nonempty_str(a, "command", w)
        if a["description"] is not None and not isinstance(a["description"], str):
            bad(f"{w}.description: string|null")
        if a["source_history_id"] is not None and not is_uuid4(a["source_history_id"]):
            bad(f"{w}.source_history_id: UUID v4|null")
        if ts(a["updated_at"], w) < ts(a["created_at"], w):
            bad(f"{w}: updated_at ≥ created_at")
        if a["alias_id"] in ids:
            bad("trùng alias_id", "E_DUPLICATE_PK")
        if a["alias_name"] in names:
            bad(f"trùng alias_name {a['alias_name']}", "E_UNIQUE_VIOLATION")
        ids.add(a["alias_id"])
        names.add(a["alias_name"])


def check_plugins(d: Json) -> None:
    if not isinstance(d, list):
        raise StorageError("E_SHAPE", "plugins.json phải là mảng")
    ids: set[str] = set()
    names: set[str] = set()
    for i, p in enumerate(d):
        w = f"plugins[{i}]"
        exact_keys(
            p,
            [
                "plugin_id",
                "name",
                "description",
                "command_name",
                "install_command",
                "uninstall_command",
                "is_installed",
                "installed_at",
            ],
            w,
        )
        pk(p, "plugin_id", w)
        if not isinstance(p["name"], str) or not re.fullmatch(r"[^\sA-Z]+", p["name"]):
            bad(f"{w}.name: chữ thường, không khoảng trắng")
        for k in ("command_name", "install_command", "uninstall_command"):
            nonempty_str(p, k, w)
        if not isinstance(p["description"], str):
            bad(f'{w}.description: string (cho phép "")')
        if not isinstance(p["is_installed"], bool):
            bad(f"{w}.is_installed: boolean")
        if p["installed_at"] is not None:
            ts(p["installed_at"], w)
            if not p["is_installed"]:
                bad(f"{w}: is_installed=false thì installed_at phải null")
        if p["plugin_id"] in ids:
            bad("trùng plugin_id", "E_DUPLICATE_PK")
        if p["name"] in names:
            bad(f"trùng name {p['name']}", "E_UNIQUE_VIOLATION")
        ids.add(p["plugin_id"])
        names.add(p["name"])


CHECKS: dict[str, Callable[[Json], None]] = {
    "config": check_config,
    "history": check_history,
    "aliases": check_aliases,
    "safety_rules": check_rules,
    "plugins": check_plugins,
}


# ---------- FK (liên tệp) ----------
def check_fk(kind: str, d: Json, refs: dict[str, Json]) -> None:
    if kind == "history":
        cfg, rule_ids = (
            refs["config"]["config_id"],
            {r["rule_id"] for r in refs["safety_rules"]},
        )
        for i, e in enumerate(d):
            if e["config_id"] != cfg:
                bad(
                    f"history[{i}].config_id không có trong config.json", "E_FK_MISSING"
                )
            for m in e["matched_rules"]:
                if m["rule_id"] not in rule_ids:
                    bad(
                        f"history[{i}] rule_id {m['rule_id']} không có trong "
                        "safety_rules.json",
                        "E_FK_MISSING",
                    )
    if kind == "aliases":
        hids = {e["history_id"] for e in refs["history"]}
        for i, a in enumerate(d):
            if (
                a["source_history_id"] is not None
                and a["source_history_id"] not in hids
            ):
                bad(
                    f"aliases[{i}].source_history_id không có trong history.json",
                    "E_FK_MISSING",
                )


# ---------- đọc + migrate ----------
def load(path: Path) -> Json:
    raw = Path(path).read_text(encoding="utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as ex:
        raise StorageError(
            "E_JSON_MALFORMED", f"{Path(path).name}: {ex.msg} (dòng {ex.lineno})"
        ) from None


def migrate_history(d: Json) -> Json:
    """Chuẩn hóa additive, idempotent.

    Thêm trường nullable thiếu = null, matched_rules thiếu = []. Không xóa/đổi tên
    trường, giữ trường lạ. Không tự suy ra trường bắt buộc không-null.
    """
    out = json.loads(json.dumps(d))
    for e in out:
        e.setdefault("explanation", None)
        e.setdefault("matched_rules", [])
        if isinstance(e.get("context"), dict):
            e["context"].setdefault("git_branch", None)
    return out


# ---------- runner ----------
def main(root: str | Path) -> int:
    root, fails, n = Path(root), 0, 0

    def report(ok: bool, label: str) -> None:
        nonlocal fails, n
        n += 1
        if not ok:
            fails += 1
        print(("PASS " if ok else "FAIL ") + label)

    refs = {}
    for kind, fn in CHECKS.items():
        p = root / "valid" / f"{kind}.json"
        try:
            d = load(p)
            fn(d)
            refs[kind] = d
            report(True, f"valid/{kind}.json")
        except StorageError as ex:
            report(False, f"valid/{kind}.json -> {ex}")
    for kind in ("history", "aliases"):
        if kind in refs:
            try:
                check_fk(kind, refs[kind], refs)
                report(True, f"valid FK {kind}")
            except StorageError as ex:
                report(False, f"valid FK {kind} -> {ex}")

    man = json.loads((root / "invalid" / "manifest.json").read_text(encoding="utf-8"))
    for fname, spec in man.items():
        try:
            d = load(root / "invalid" / fname)
            CHECKS[spec["kind"]](d)
            check_fk(spec["kind"], d, refs)
            report(
                False,
                f"invalid/{fname}: lẽ ra phải lỗi {spec['expected_code']} nhưng hợp lệ",
            )
        except StorageError as ex:
            report(
                ex.code == spec["expected_code"],
                f"invalid/{fname} -> {ex.code} (kỳ vọng {spec['expected_code']})",
            )

    src = load(root / "migration" / "history_legacy_missing_optional.json")
    exp = load(root / "migration" / "history_legacy_missing_optional.expected.json")
    try:
        check_history(src)
        report(False, "migration: bản legacy lẽ ra phải bị từ chối khi chưa migrate")
    except StorageError:
        report(True, "migration: legacy bị từ chối trước khi migrate")
    mig = migrate_history(src)
    try:
        check_history(mig)
        report(mig == exp, "migration: kết quả khớp expected (giữ trường lạ)")
        report(migrate_history(mig) == mig, "migration: idempotent")
    except StorageError as ex:
        report(False, f"migration: sau migrate vẫn lỗi -> {ex}")

    print(f"\n{n - fails}/{n} đạt")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(
        main(
            sys.argv[1]
            if len(sys.argv) > 1
            else Path(__file__).parent / "fixtures" / "storage"
        )
    )
