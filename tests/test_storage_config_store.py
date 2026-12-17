"""ConfigStore: defaults on first run, validation, updates, corrupt files."""

from __future__ import annotations

import errno
import json
import os
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from ezcli.storage import (
    ConfigStore,
    JsonStore,
    SchemaViolation,
    StorageError,
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    StorageWriteError,
    SystemConfig,
    validate_config,
)
from ezcli.storage.validation import is_uuid4

FIXTURES = Path(__file__).parent / "fixtures" / "storage"
ICT = timezone(timedelta(hours=7))


class FakeClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 17, 9, 0, 0, tzinfo=ICT)

    def __call__(self) -> datetime:
        return self.now

    def tick(self) -> None:
        self.now += timedelta(minutes=5)


def make_store(path: Path, clock: FakeClock | None = None) -> ConfigStore:
    return ConfigStore(JsonStore(), path, clock=clock or FakeClock())


def read_json(path: Path) -> dict[str, object]:
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


# ------------------------------------------------------------------ first run
def test_first_load_creates_default_file(tmp_path: Path) -> None:
    path = tmp_path / "cfg" / "config.json"
    config = make_store(path).load()
    assert is_uuid4(config.config_id)
    assert config.model_name == "qwen2.5-coder:3b"
    assert config.api_endpoint == "http://localhost:11434"
    assert config.timeout_seconds == 30
    assert config.temperature == 0.2
    assert config.default_shell == "bash"
    assert config.confirm_execution is True
    assert config.max_history_entries == 1000
    assert config.updated_at == datetime(2026, 12, 17, 9, 0, 0, tzinfo=ICT)
    on_disk = read_json(path)
    assert on_disk["updated_at"] == "2026-12-17T09:00:00.000+07:00"
    validate_config(on_disk)


def test_config_id_is_stable_across_loads(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    first = make_store(path).load()
    assert make_store(path).load().config_id == first.config_id


def test_existing_valid_fixture_is_loaded_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    original = (FIXTURES / "valid" / "config.json").read_bytes()
    path.write_bytes(original)
    config = make_store(path).load()
    assert config.config_id == "11111111-2222-4333-8444-555555555555"
    assert config.updated_at == datetime(2026, 12, 1, 9, 0, 0, tzinfo=ICT)
    assert path.read_bytes() == original  # reading never rewrites


def test_to_dict_from_dict_roundtrip() -> None:
    raw = json.loads((FIXTURES / "valid" / "config.json").read_text(encoding="utf-8"))
    config = SystemConfig.from_dict(raw)
    out = config.to_dict()
    # The fixture uses second precision; to_dict always writes milliseconds.
    assert out.pop("updated_at") == "2026-12-01T09:00:00.000+07:00"
    assert raw.pop("updated_at") == "2026-12-01T09:00:00+07:00"
    assert out == raw
    assert SystemConfig.from_dict(config.to_dict()) == config


# --------------------------------------------------------------------- update
def test_update_persists_and_keeps_config_id(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    clock = FakeClock()
    store = make_store(path, clock)
    before = store.load()
    clock.tick()
    after = store.update(timeout_seconds=60, default_shell="zsh")
    assert after.timeout_seconds == 60
    assert after.default_shell == "zsh"
    assert after.config_id == before.config_id
    assert after.updated_at == clock.now > before.updated_at
    assert make_store(path, clock).load() == after


def test_update_preserves_unknown_fields(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    data = read_json(FIXTURES / "valid" / "config.json")
    data["x_future_option"] = {"keep": True}
    path.write_text(json.dumps(data), encoding="utf-8")
    make_store(path).update(temperature=0.5)
    assert read_json(path)["x_future_option"] == {"keep": True}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("timeout_seconds", 3),
        ("timeout_seconds", 121),
        ("timeout_seconds", True),
        ("timeout_seconds", 30.5),
        ("temperature", 1.5),
        ("temperature", -0.1),
        ("temperature", "0.2"),
        ("default_shell", "fish"),
        ("confirm_execution", False),
        ("max_history_entries", 0),
        ("max_history_entries", 1001),
        ("api_endpoint", "ftp://localhost"),
        ("api_endpoint", "localhost:11434"),
        ("api_endpoint", "http://["),
        ("api_endpoint", "http://[::1"),
        ("api_endpoint", "https://"),
        ("model_name", "   "),
    ],
)
def test_invalid_update_is_rejected_and_file_untouched(
    tmp_path: Path, field: str, value: object
) -> None:
    path = tmp_path / "config.json"
    store = make_store(path)
    store.load()
    before = path.read_bytes()
    with pytest.raises(StorageValidationError) as info:
        store.update(**{field: value})  # type: ignore[arg-type]
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert path.read_bytes() == before


@pytest.mark.parametrize("field", ["config_id", "updated_at", "unknown_field"])
def test_non_editable_fields_raise_value_error(tmp_path: Path, field: str) -> None:
    store = make_store(tmp_path / "config.json")
    with pytest.raises(ValueError, match="cannot be changed"):
        store.update(**{field: "x"})


def test_save_requires_the_same_config_id(tmp_path: Path) -> None:
    store = make_store(tmp_path / "config.json")
    current = store.load()
    other = SystemConfig(
        **{**current.__dict__, "config_id": "0" * 8 + "-0000-4000-8000-" + "0" * 12}
    )
    with pytest.raises(StorageValidationError):
        store.save(other)
    saved = store.save(SystemConfig(**{**current.__dict__, "timeout_seconds": 45}))
    assert saved.timeout_seconds == 45
    assert saved.config_id == current.config_id


# ----------------------------------------------------- corrupt / unreadable
def _invalid_config_cases() -> list[tuple[str, str]]:
    manifest = json.loads(
        (FIXTURES / "invalid" / "manifest.json").read_text(encoding="utf-8")
    )
    return [
        (name, spec["expected_code"])
        for name, spec in manifest.items()
        if spec["kind"] == "config"
    ]


def test_manifest_has_config_cases() -> None:
    # Guards against the manifest filter silently matching nothing.
    assert len(_invalid_config_cases()) >= 6


@pytest.mark.parametrize(("name", "expected"), _invalid_config_cases())
def test_invalid_config_fixture_gives_its_expected_code(
    tmp_path: Path, name: str, expected: str
) -> None:
    path = tmp_path / name
    original = (FIXTURES / "invalid" / name).read_bytes()
    path.write_bytes(original)
    with pytest.raises(StorageError) as info:
        make_store(path).load()
    assert info.value.code.value == expected
    assert path.read_bytes() == original  # corrupt/invalid file is never modified


def test_corrupt_config_blocks_update_until_repaired(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    original = (FIXTURES / "invalid" / "config_malformed.json").read_bytes()
    path.write_bytes(original)
    store = make_store(path)
    with pytest.raises(StorageReadError):
        store.load()
    with pytest.raises(StorageError):
        store.update(timeout_seconds=60)
    assert path.read_bytes() == original

    path.write_bytes((FIXTURES / "valid" / "config.json").read_bytes())
    assert store.update(timeout_seconds=60).timeout_seconds == 60


def test_validate_config_matches_the_reference_validator() -> None:
    valid = read_json(FIXTURES / "valid" / "config.json")
    validate_config(valid)
    broken = dict(valid)
    del broken["updated_at"]
    with pytest.raises(SchemaViolation):
        validate_config(broken)
    with pytest.raises(SchemaViolation) as info:
        validate_config([])
    assert info.value.code is StorageErrorCode.SHAPE


def test_write_failure_on_first_run_leaves_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_replace(_src: object, _dst: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(StorageWriteError) as info:
        make_store(tmp_path / "config.json").load()
    assert info.value.code is StorageErrorCode.IO
    assert sorted(p.name for p in tmp_path.iterdir()) == []  # no config, no temp


def test_unusable_directory_is_reported_as_io_error(tmp_path: Path) -> None:
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(StorageError) as info:
        make_store(blocker / "config.json").load()
    assert info.value.code in {
        StorageErrorCode.IO,
        StorageErrorCode.PERMISSION_DENIED,
    }
    assert blocker.read_text(encoding="utf-8") == "x"


def test_utc_clock_is_formatted_with_offset(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    clock = FakeClock()
    clock.now = datetime(2026, 12, 17, 2, 0, 0, tzinfo=UTC)
    make_store(path, clock).load()
    assert read_json(path)["updated_at"] == "2026-12-17T02:00:00.000+00:00"


MALFORMED_ENDPOINTS = [
    "http://[",
    "http://[::1",
    "https://[",
    "http://[]x",
    "",
    "http://",
    42,
]


@pytest.mark.parametrize("endpoint", MALFORMED_ENDPOINTS)
def test_validate_config_never_leaks_a_raw_value_error(endpoint: object) -> None:
    data = read_json(FIXTURES / "valid" / "config.json")
    data["api_endpoint"] = endpoint
    with pytest.raises(SchemaViolation) as info:
        validate_config(data)
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID


def test_malformed_endpoint_on_disk_is_a_validation_error_and_file_kept(
    tmp_path: Path,
) -> None:
    path = tmp_path / "config.json"
    data = read_json(FIXTURES / "valid" / "config.json")
    data["api_endpoint"] = "http://["
    original = json.dumps(data).encode("utf-8")
    path.write_bytes(original)
    with pytest.raises(StorageValidationError) as info:
        make_store(path).load()
    assert info.value.code is StorageErrorCode.SCHEMA_INVALID
    assert path.read_bytes() == original
