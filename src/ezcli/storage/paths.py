"""Where the JSON files live."""

from __future__ import annotations

import os
from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path
from typing import Final

APP_DIR_NAME: Final = "ezcli"
ENV_CONFIG_DIR: Final = "EZCLI_CONFIG_DIR"
ENV_DATA_DIR: Final = "EZCLI_DATA_DIR"


class Location(StrEnum):
    CONFIG = "config"
    DATA = "data"


FILE_LOCATIONS: Final[Mapping[str, Location]] = {
    "config.json": Location.CONFIG,
    "safety_rules.json": Location.CONFIG,
    "aliases.json": Location.CONFIG,
    "history.json": Location.DATA,
    "plugins.json": Location.DATA,
}


def _resolve(
    env: Mapping[str, str], override: str, xdg: str, fallback: tuple[str, ...]
) -> Path:
    explicit = env.get(override)
    if explicit:
        return Path(explicit).expanduser()
    xdg_value = env.get(xdg)
    if xdg_value and Path(xdg_value).is_absolute():
        return Path(xdg_value) / APP_DIR_NAME
    return Path.home().joinpath(*fallback, APP_DIR_NAME)


def config_dir(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    return _resolve(env, ENV_CONFIG_DIR, "XDG_CONFIG_HOME", (".config",))


def data_dir(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    return _resolve(env, ENV_DATA_DIR, "XDG_DATA_HOME", (".local", "share"))


def storage_path(filename: str, env: Mapping[str, str] | None = None) -> Path:
    try:
        location = FILE_LOCATIONS[filename]
    except KeyError:
        raise ValueError(f"unknown storage file: {filename}") from None
    base = config_dir(env) if location is Location.CONFIG else data_dir(env)
    return base / filename
