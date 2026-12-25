"""HA-05: history integration evidence for PA04 TC-05, TC-06 and TC-08.

These tests use the *default* application wiring (storage paths come from
``EZCLI_DATA_DIR``/``EZCLI_CONFIG_DIR``, set per test by ``conftest.py``), a mock
LLM, and the real Bash executor. They check three things across the whole path
(pipeline -> ``history.json`` -> HistoryService -> History screen):

* one data source: everything reads and writes ``<data dir>/history.json``;
* the PA03 schema of what is written and read back after a restart;
* list and fuzzy search behaviour as the user sees it.

Live Ollama acceptance stays out of scope (NOT RUN).
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from textual.widgets import Input, OptionList, Static, TextArea

from ezcli.application import CommandService
from ezcli.llm import LLMResult
from ezcli.tui import (
    EMPTY_HISTORY_MESSAGE,
    NO_MATCH_HISTORY_MESSAGE,
    ConfirmScreen,
    EZcliApp,
    HistoryScreen,
    UIState,
)

ICT = timezone(timedelta(hours=7))
CONFIG_ID = "11111111-2222-4333-8444-555555555555"
HISTORY_FIELDS = {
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
}
CONTEXT_FIELDS = {
    "context_id",
    "working_directory",
    "current_shell",
    "os_distribution",
    "git_branch",
    "captured_at",
}
TC08_PROMPT = "Liệt kê danh sách tệp trong thư mục hiện tại"


class _FakeLLM:
    """Offline LLM double returning a fixed command."""

    def __init__(self, command: str = "ls") -> None:
        self.command = command

    def generate(self, prompt: str, context: dict[str, str] | None = None) -> LLMResult:
        _ = prompt, context
        return LLMResult(success=True, content=self.command)

    def explain(self, command: str) -> LLMResult:
        return LLMResult(success=True, content=f"Giải thích {command}")


def _load_validator() -> ModuleType:
    path = Path(__file__).with_name("validate_fixtures.py")
    spec = importlib.util.spec_from_file_location("validate_fixtures", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ui_state(app: EZcliApp) -> UIState:
    """Read the state through a function so mypy does not narrow it between asserts."""
    return app.state


def _history_path(tmp_path: Path) -> Path:
    return tmp_path / "data" / "history.json"


def _new_app(command: str = "ls") -> EZcliApp:
    """App built exactly like production: default recorder, default History service."""
    return EZcliApp(service=CommandService(llm_client=_FakeLLM(command)))


def _entry(
    *,
    prompt: str,
    command: str,
    when: datetime,
    status: str = "success",
    safety: str = "safe",
    exit_code: int | None = 0,
) -> dict[str, Any]:
    """One valid PA03 ``history.json`` entry, as it would already sit on disk."""
    history_id = str(uuid.uuid4())
    context_id = str(uuid.uuid4())
    ran = status in {"success", "failed"}
    return {
        "history_id": history_id,
        "context_id": context_id,
        "config_id": CONFIG_ID,
        "prompt": prompt,
        "command": command,
        "explanation": None,
        "model_name": "qwen2.5-coder:3b",
        "safety_level": safety,
        "status": status,
        "exit_code": exit_code if ran else None,
        "stdout": "" if ran else None,
        "stderr": "" if ran else None,
        "execution_duration_ms": 7 if ran else None,
        "timestamp": (when + timedelta(seconds=3)).isoformat(timespec="milliseconds"),
        "context": {
            "context_id": context_id,
            "working_directory": "/home/user/project",
            "current_shell": "/bin/bash",
            "os_distribution": "Ubuntu 24.04",
            "git_branch": None,
            "captured_at": when.isoformat(timespec="milliseconds"),
        },
        "matched_rules": [],
    }


def _seed(tmp_path: Path, entries: list[dict[str, Any]]) -> Path:
    path = _history_path(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def _row_texts(screen: HistoryScreen) -> list[str]:
    option_list = screen.query_one("#history-list", OptionList)
    return [
        option_list.get_option_at_index(index).prompt.plain  # type: ignore[union-attr]
        for index in range(option_list.option_count)
    ]


def _expected_time(entry: dict[str, Any]) -> str:
    stamp = datetime.fromisoformat(entry["timestamp"])
    return stamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")


# --------------------------------------------------------------------- TC-05
def test_tc05_empty_then_populated_history_from_the_same_file(
    tmp_path: Path,
) -> None:
    """TC-05: /history is empty without error, then lists the records on disk."""
    base = datetime(2026, 12, 18, 9, 0, 0, tzinfo=ICT)
    older = _entry(prompt="tao thu muc ab", command="mkdir ab", when=base)
    newer = _entry(
        prompt="doc tep thieu",
        command="cat missing.txt",
        when=base + timedelta(minutes=5),
        status="failed",
        exit_code=1,
    )

    async def _test() -> None:
        app = _new_app()
        history_path = _history_path(tmp_path)
        async with app.run_test() as pilot:
            # Steps 1-2: no history file yet.
            await pilot.press(*"/history", "enter")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)
            status = app.screen.query_one("#history-status", Static)
            assert EMPTY_HISTORY_MESSAGE in str(status.content)
            assert app.screen.query_one("#history-list", OptionList).display is False
            assert not history_path.exists()  # reading never creates the file
            await pilot.press("escape")
            await pilot.pause()
            assert _ui_state(app) == UIState.IDLE

            # Step 3: records appear on disk while EZcli stays open.
            _seed(tmp_path, [older, newer])

            # Step 4: the same running app now lists them, newest first.
            await pilot.press(*"/history", "enter")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)
            rows = _row_texts(app.screen)
            assert len(rows) == 2
            assert "cat missing.txt" in rows[0] and "mkdir ab" in rows[1]
            for row, entry in zip(rows, (newer, older), strict=True):
                assert _expected_time(entry) in row
                assert f"Status: {entry['status']}" in row
                assert f"[{entry['safety_level'].upper()}]" in row
                assert f"Prompt : {entry['prompt']}" in row
                assert f"Command: {entry['command']}" in row
                assert f"Exit Code: {entry['exit_code']}" in row

    asyncio.run(_test())


# --------------------------------------------------------------------- TC-06
def test_tc06_fuzzy_search_no_match_then_clear_restores_the_list(
    tmp_path: Path,
) -> None:
    """TC-06: unmatched keyword gives a message and no error; clearing restores all."""
    base = datetime(2026, 12, 18, 9, 0, 0, tzinfo=ICT)
    entries = [
        _entry(prompt="tao thu muc ab", command="mkdir ab", when=base),
        _entry(
            prompt="tao tep khn",
            command="touch khn.txt",
            when=base + timedelta(minutes=1),
        ),
        _entry(
            prompt="Liệt kê tệp lớn",
            command="du -sh * | sort -rh",
            when=base + timedelta(minutes=2),
        ),
    ]
    history_path = _seed(tmp_path, entries)
    before = history_path.read_bytes()

    async def _test() -> None:
        app = _new_app()
        async with app.run_test() as pilot:
            await pilot.press(*"/history", "enter")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)
            assert len(_row_texts(app.screen)) == 3

            # Steps 2-3: keyword that matches nothing.
            keyword = "docker compose up"
            await pilot.press(*keyword)
            await pilot.pause()
            status = app.screen.query_one("#history-status", Static)
            assert NO_MATCH_HISTORY_MESSAGE in str(status.content)
            assert app.screen.query_one("#history-list", OptionList).display is False
            assert app.is_running

            # Step 4: clear the keyword, the whole list is back.
            await pilot.press(*["backspace"] * len(keyword))
            await pilot.pause()
            assert app.screen.query_one("#history-filter", Input).value == ""
            assert len(_row_texts(app.screen)) == 3

            # Fuzzy: typo, missing accents and case still find the right rows.
            await pilot.press(*"mkdri")
            await pilot.pause()
            rows = _row_texts(app.screen)
            assert len(rows) == 1 and "mkdir ab" in rows[0]
            await pilot.press(*["backspace"] * len("mkdri"))
            await pilot.press(*"LIET KE TEP")
            await pilot.pause()
            rows = _row_texts(app.screen)
            assert len(rows) == 1 and "du -sh" in rows[0]

        assert history_path.read_bytes() == before  # searching never writes

    asyncio.run(_test())


# --------------------------------------------------------------------- TC-08
def _run_ls_through_the_ui(app: EZcliApp) -> Any:
    async def _flow() -> None:
        async with app.run_test() as pilot:
            app.query_one("#prompt", TextArea).load_text(TC08_PROMPT)
            await pilot.press("enter")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert _ui_state(app) == UIState.REVIEW
            await pilot.press("e")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)
            await pilot.press("y")
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert _ui_state(app) == UIState.IDLE

    return asyncio.run(_flow())


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs Bash")
def test_tc08_one_pa03_record_on_disk_and_read_back_after_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TC-08: run `ls` through the UI, check history.json, restart, check /history."""
    workdir = tmp_path / "work"
    workdir.mkdir()
    (workdir / "alpha.txt").write_text("x", encoding="utf-8")
    monkeypatch.chdir(workdir)
    monkeypatch.setenv("SHELL", "/bin/bash")  # see the xfail test below

    # Steps 1-2: prompt -> SAFE command -> confirm -> real Bash.
    _run_ls_through_the_ui(_new_app("ls"))

    # Step 3: the file on disk.
    history_path = _history_path(tmp_path)
    data = json.loads(history_path.read_text(encoding="utf-8"))
    assert isinstance(data, list) and len(data) == 1
    record = data[0]
    assert set(record) == HISTORY_FIELDS
    assert set(record["context"]) == CONTEXT_FIELDS
    assert record["matched_rules"] == []
    assert record["prompt"] == TC08_PROMPT and record["command"] == "ls"
    assert record["safety_level"] == "safe" and record["status"] == "success"
    assert record["exit_code"] == 0 and record["stderr"] == ""
    assert "alpha.txt" in record["stdout"]
    assert isinstance(record["execution_duration_ms"], int)
    assert record["execution_duration_ms"] >= 0
    assert record["context"]["context_id"] == record["context_id"]
    assert record["context"]["working_directory"] == str(workdir)
    config = json.loads(
        (tmp_path / "config" / "config.json").read_text(encoding="utf-8")
    )
    assert record["config_id"] == config["config_id"]
    _load_validator().check_history(data)  # same checker as the fixtures

    # One data source: no legacy file next to the code, one history file on disk.
    assert not (workdir / ".ezcli_history.json").exists()
    assert not (tmp_path / ".ezcli_history.json").exists()
    assert [p.name for p in history_path.parent.glob("*history*")] == ["history.json"]

    # Steps 4-5: a brand-new app (restart) reads the same record back.
    async def _after_restart() -> None:
        app = _new_app("ls")
        async with app.run_test() as pilot:
            await pilot.press(*"/history", "enter")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)
            rows = _row_texts(app.screen)
            assert len(rows) == 1
            assert _expected_time(record) in rows[0]
            assert "Status: success" in rows[0] and "[SAFE]" in rows[0]
            assert f"Prompt : {TC08_PROMPT}" in rows[0]
            assert "Command: ls" in rows[0] and "Exit Code: 0" in rows[0]

    asyncio.run(_after_restart())
    assert json.loads(history_path.read_text(encoding="utf-8")) == data  # read-only


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs Bash")
def test_tc08_a_second_command_appends_to_the_same_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The restart in TC-08 must append to the existing file, not start a new one."""
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    monkeypatch.setenv("SHELL", "/bin/bash")

    _run_ls_through_the_ui(_new_app("ls"))
    _run_ls_through_the_ui(_new_app("pwd"))

    data = json.loads(_history_path(tmp_path).read_text(encoding="utf-8"))
    assert [entry["command"] for entry in data] == ["ls", "pwd"]
    assert len({entry["history_id"] for entry in data}) == 2
    _load_validator().check_history(data)


@pytest.mark.xfail(
    strict=True,
    reason=(
        "BLOCKER (HAO-03/HAO-04): get_environment_context() records an empty "
        "current_shell when $SHELL is unset (PowerShell/CMD), history.json then "
        "rejects the record (E_SCHEMA_INVALID) and nothing is saved."
    ),
)
@pytest.mark.skipif(shutil.which("bash") is None, reason="needs Bash")
def test_tc08_record_is_saved_even_when_shell_env_is_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workdir = tmp_path / "work"
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    monkeypatch.delenv("SHELL", raising=False)

    _run_ls_through_the_ui(_new_app("ls"))

    data = json.loads(_history_path(tmp_path).read_text(encoding="utf-8"))
    assert len(data) == 1
