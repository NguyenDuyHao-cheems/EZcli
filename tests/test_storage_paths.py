"""Tests for ezcli.storage.paths (storage_contract.md §1)."""

from __future__ import annotations

from pathlib import Path

import pytest

from ezcli.storage import paths


def test_explicit_override_wins_over_xdg(tmp_path: Path) -> None:
    env = {
        "EZCLI_CONFIG_DIR": str(tmp_path / "cfg"),
        "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
    }
    assert paths.config_dir(env) == tmp_path / "cfg"


def test_xdg_home_gets_app_subdirectory(tmp_path: Path) -> None:
    env = {"XDG_DATA_HOME": str(tmp_path)}
    assert paths.data_dir(env) == tmp_path / "ezcli"


def test_relative_xdg_value_is_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", classmethod(lambda _cls: Path("/home/u")))
    env = {"XDG_CONFIG_HOME": "relative/dir"}
    assert paths.config_dir(env) == Path("/home/u/.config/ezcli")


def test_defaults_follow_xdg_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "home", classmethod(lambda _cls: Path("/home/u")))
    assert paths.config_dir({}) == Path("/home/u/.config/ezcli")
    assert paths.data_dir({}) == Path("/home/u/.local/share/ezcli")


def test_files_map_to_expected_directory(tmp_path: Path) -> None:
    env = {
        "EZCLI_CONFIG_DIR": str(tmp_path / "c"),
        "EZCLI_DATA_DIR": str(tmp_path / "d"),
    }
    assert paths.storage_path("config.json", env) == tmp_path / "c" / "config.json"
    assert paths.storage_path("history.json", env) == tmp_path / "d" / "history.json"


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("config.json", paths.Location.CONFIG),
        ("safety_rules.json", paths.Location.CONFIG),
        ("aliases.json", paths.Location.CONFIG),
        ("history.json", paths.Location.DATA),
        ("plugins.json", paths.Location.DATA),
    ],
)
def test_agreed_d1_mapping(filename: str, expected: paths.Location) -> None:
    assert paths.FILE_LOCATIONS[filename] is expected
    assert set(paths.FILE_LOCATIONS) == {
        "config.json",
        "safety_rules.json",
        "aliases.json",
        "history.json",
        "plugins.json",
    }


def test_unknown_file_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown storage file"):
        paths.storage_path("other.json", {})
