"""Isolate tests from the user's configuration and history."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolate_ezcli_storage(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("EZCLI_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("EZCLI_DATA_DIR", str(tmp_path / "data"))
