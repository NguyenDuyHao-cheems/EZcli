"""Offline E2E and UI regression tests for DUONG-05 (PA04 TC-01/02/04/10)."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.error import URLError

import pytest
from textual.widgets import Input, OptionList, Static, TextArea

from ezcli.application import CommandService
from ezcli.llm import OllamaClient
from ezcli.llm.debug_logging import LLM_LOGGER_NAME, configure_llm_logger
from ezcli.tui import (
    OLLAMA_UNAVAILABLE_MESSAGE,
    AliasFormScreen,
    AliasScreen,
    ConfirmScreen,
    EZcliApp,
    HistoryScreen,
    ModifyScreen,
    UIState,
)


class _FakeHTTPResponse:
    """Minimal context-manager HTTP response for patching ``ezcli.llm.urlopen``."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        _ = exc_type, exc, tb


def _ollama_chat_response(content: str) -> _FakeHTTPResponse:
    return _FakeHTTPResponse({"message": {"content": content}})


async def _wait_event(event: threading.Event, timeout: float = 2.0) -> bool:
    """Wait for a threading.Event without borrowing a ThreadPoolExecutor thread."""
    deadline = time.monotonic() + timeout
    while not event.is_set():
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(0.01)
    return True


@pytest.fixture(autouse=True)
def _clean_llm_logger_handlers() -> Iterator[None]:
    """Close and detach per-test FileHandlers added to the global LLM logger."""
    logger = logging.getLogger(LLM_LOGGER_NAME)
    before = list(logger.handlers)
    yield
    for handler in list(logger.handlers):
        if handler not in before:
            logger.removeHandler(handler)
            handler.close()


def _make_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create an isolated Bash workspace with SHELL set even in bare containers."""
    work_dir = tmp_path / "workspace"
    work_dir.mkdir()
    (work_dir / "alpha.py").write_text("print('alpha')\n", encoding="utf-8")
    (work_dir / "beta.txt").write_text("beta\n", encoding="utf-8")
    monkeypatch.setenv("SHELL", "/bin/bash")
    monkeypatch.chdir(work_dir)
    monkeypatch.setattr(
        "ezcli.llm.configure_llm_logger",
        lambda _log_path=None: configure_llm_logger(tmp_path / "llm-debug.json"),
    )
    return work_dir


def _make_e2e_app() -> EZcliApp:
    """Build EZcliApp with real OllamaClient, CommandService, storage, and Bash."""
    return EZcliApp(service=CommandService(llm_client=OllamaClient()))


def _ui_state(app: EZcliApp) -> UIState:
    return app.state


def test_tc01_safe_command_generate_confirm_execute_and_history_e2e(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PA04 TC-01: prompt -> SAFE -> E -> Y -> real Bash -> /history & restart."""
    work_dir = _make_workspace(tmp_path, monkeypatch)
    history_file = tmp_path / "data" / "history.json"
    prompt_text = "liệt kê các tệp trong thư mục hiện tại"

    async def _test() -> None:
        with patch(
            "ezcli.llm.urlopen",
            return_value=_ollama_chat_response("ls"),
        ) as mock_urlopen:
            app = _make_e2e_app()
            async with app.run_test() as pilot:
                prompt_box = app.query_one("#prompt", TextArea)
                await pilot.press(*prompt_text, "enter")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()

                assert mock_urlopen.call_count == 1
                assert _ui_state(app) == UIState.REVIEW
                assert prompt_box.disabled is True
                review_text = str(app.query_one("#result", Static).content)
                assert "ls" in review_text
                assert "[SAFE]" in review_text
                actions_text = str(app.query_one("#actions", Static).content)
                assert "[E]xecute" in actions_text
                assert "[D]escribe" in actions_text
                assert "[A]bort" in actions_text

                # Confirmation modal appears before any execution or history write.
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                assert not history_file.exists()

                # Confirm with Y -> runs real `bash -c ls` in work_dir.
                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()

                assert _ui_state(app) == UIState.IDLE
                assert prompt_box.disabled is False
                assert app.focused is prompt_box
                result_text = str(app.query_one("#result", Static).content)
                assert "Trạng thái: success" in result_text
                assert "Mã thoát: 0" in result_text
                assert "alpha.py" in result_text
                assert "beta.txt" in result_text

                # Verify typing /history through the slash menu opens HistoryScreen.
                await pilot.press(*"/history", "enter")
                await pilot.pause()
                assert isinstance(app.screen, HistoryScreen)
                option_list = app.screen.query_one("#history-list", OptionList)
                assert option_list.option_count == 1
                detail_text = str(
                    app.screen.query_one("#history-detail", Static).content
                )
                assert prompt_text in detail_text
                assert "ls" in detail_text
                assert "[SAFE]" in detail_text
                assert "Mã thoát: 0" in detail_text
                assert "alpha.py" in detail_text
                assert str(work_dir) in detail_text

        # Verify persisted PA03 history.json and absence of legacy file.
        assert history_file.exists()
        assert not (work_dir / ".ezcli_history.json").exists()
        saved = json.loads(history_file.read_text(encoding="utf-8"))
        assert len(saved) == 1
        assert saved[0]["prompt"] == prompt_text
        assert saved[0]["command"] == "ls"
        assert saved[0]["safety_level"] == "safe"
        assert saved[0]["status"] == "success"
        assert saved[0]["exit_code"] == 0
        assert saved[0]["matched_rules"] == []
        assert saved[0]["execution_duration_ms"] >= 0
        assert saved[0]["timestamp"]
        assert saved[0]["context"]["working_directory"] == str(work_dir)

        # Fresh EZcliApp instance reads the persisted entry on restart.
        restarted = _make_e2e_app()
        async with restarted.run_test() as pilot:
            await pilot.press("f2")
            await pilot.pause()
            assert isinstance(restarted.screen, HistoryScreen)
            assert (
                restarted.screen.query_one("#history-list", OptionList).option_count
                == 1
            )

    asyncio.run(_test())


def test_tc02_describe_and_abort_never_executes_or_records_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PA04 TC-02 & ui_contract §4.1: describe, cancel confirm, abort -> 0 writes."""
    _make_workspace(tmp_path, monkeypatch)
    history_file = tmp_path / "data" / "history.json"
    prompt_text = "tìm tất cả tệp .py trong thư mục hiện tại"

    async def _test() -> None:
        responses = iter(
            [
                _ollama_chat_response("pwd"),
                _ollama_chat_response('find . -name "*.py"'),
                _ollama_chat_response(
                    "Lệnh find tìm đệ quy từ thư mục hiện tại (.) các tệp khớp *.py."
                ),
            ]
        )

        with patch("ezcli.llm.urlopen", side_effect=lambda *_a, **_k: next(responses)):
            app = _make_e2e_app()
            async with app.run_test() as pilot:
                prompt_box = app.query_one("#prompt", TextArea)

                # Seed 1 baseline history record so initial count is non-zero.
                prompt_box.load_text("in thư mục hiện tại")
                await pilot.press("enter")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                await pilot.press("e")
                await pilot.pause()
                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()

                # Step 1: check baseline count in /history (1 record) and exit.
                prompt_box.load_text("/history")
                await pilot.press("enter")
                await pilot.pause()
                assert isinstance(app.screen, HistoryScreen)
                baseline_count = app.screen.query_one(
                    "#history-list", OptionList
                ).option_count
                assert baseline_count == 1
                await pilot.press("escape")
                await pilot.pause()

                with patch("ezcli.application.execute_command") as spy_exec:
                    # Step 2-3: generate `find . -name "*.py"` -> REVIEW [SAFE].
                    prompt_box.load_text(prompt_text)
                    await pilot.press("enter")
                    await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                    await pilot.pause()
                    assert _ui_state(app) == UIState.REVIEW
                    review_text = str(app.query_one("#result", Static).content)
                    assert 'find . -name "*.py"' in review_text
                    assert "[SAFE]" in review_text

                    # Step 4-5: press D -> displays explanation while staying in REVIEW.
                    await pilot.press("d")
                    await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                    await pilot.pause()
                    assert _ui_state(app) == UIState.REVIEW
                    explained_text = str(app.query_one("#result", Static).content)
                    assert "tìm đệ quy" in explained_text
                    assert "*.py" in explained_text

                    # Separate ConfirmScreen cancel check (ui_contract.md §4.1):
                    # N / Esc returns to REVIEW without executing or recording.
                    await pilot.press("e")
                    await pilot.pause()
                    assert isinstance(app.screen, ConfirmScreen)
                    await pilot.press("n")
                    await pilot.pause()
                    assert not isinstance(app.screen, ConfirmScreen)
                    assert _ui_state(app) == UIState.REVIEW

                    await pilot.press("e")
                    await pilot.pause()
                    assert isinstance(app.screen, ConfirmScreen)
                    await pilot.press("escape")
                    await pilot.pause()
                    assert _ui_state(app) == UIState.REVIEW

                    # Step 6: press A to abort -> IDLE, focus returns to #prompt.
                    await pilot.press("a")
                    await pilot.pause()
                    assert _ui_state(app) == UIState.IDLE
                    assert prompt_box.disabled is False
                    assert app.focused is prompt_box
                    assert spy_exec.call_count == 0

                # Step 7: /history and history.json keep exact baseline count (1).
                prompt_box.load_text("/history")
                await pilot.press("enter")
                await pilot.pause()
                assert isinstance(app.screen, HistoryScreen)
                assert (
                    app.screen.query_one("#history-list", OptionList).option_count
                    == baseline_count
                )

        saved = json.loads(history_file.read_text(encoding="utf-8"))
        assert len(saved) == 1

    asyncio.run(_test())


def test_tc04_ollama_unavailable_preserves_session_and_retries_after_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PA04 TC-04: connection/timeout error preserves prompt; retry succeeds after."""
    _make_workspace(tmp_path, monkeypatch)
    history_file = tmp_path / "data" / "history.json"
    prompt_text = "liệt kê các tệp trong thư mục hiện tại"

    async def _test() -> None:
        mode = {"state": "refused"}

        def fake_urlopen(*_args: object, **_kwargs: object) -> _FakeHTTPResponse:
            if mode["state"] == "refused":
                raise URLError("Connection refused")
            if mode["state"] == "timeout":
                raise TimeoutError("timed out")
            return _ollama_chat_response("ls")

        with patch("ezcli.llm.urlopen", side_effect=fake_urlopen):
            app = _make_e2e_app()
            async with app.run_test() as pilot:
                prompt_box = app.query_one("#prompt", TextArea)
                prompt_box.load_text(prompt_text)

                # Step 1-2: Ollama down (refused & timeout) -> exact TC-04 message,
                # 0 Bash executions, prompt preserved for immediate retry.
                with patch("ezcli.application.execute_command") as spy_exec:
                    await pilot.press("enter")
                    await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                    await pilot.pause()

                    assert app.is_running
                    assert _ui_state(app) == UIState.IDLE
                    assert prompt_box.disabled is False
                    assert app.focused is prompt_box
                    assert prompt_box.text == prompt_text
                    assert OLLAMA_UNAVAILABLE_MESSAGE in str(
                        app.query_one("#result", Static).content
                    )
                    assert not history_file.exists()

                    mode["state"] = "timeout"
                    await pilot.press("enter")
                    await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                    await pilot.pause()
                    assert _ui_state(app) == UIState.IDLE
                    assert prompt_box.text == prompt_text
                    assert OLLAMA_UNAVAILABLE_MESSAGE in str(
                        app.query_one("#result", Static).content
                    )
                    assert not history_file.exists()
                    assert spy_exec.call_count == 0

                # Step 3-4: Ollama recovers -> retry with preserved prompt succeeds.
                mode["state"] = "online"
                await pilot.press("enter")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()

                assert _ui_state(app) == UIState.REVIEW
                assert "ls" in str(app.query_one("#result", Static).content)

                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()

                assert _ui_state(app) == UIState.IDLE
                result_text = str(app.query_one("#result", Static).content)
                assert "Mã thoát: 0" in result_text
                assert "alpha.py" in result_text

        saved = json.loads(history_file.read_text(encoding="utf-8"))
        assert len(saved) == 1
        assert saved[0]["command"] == "ls"

    asyncio.run(_test())


def test_tc10_empty_and_whitespace_prompt_ignored_without_llm_bash_or_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PA04 TC-10: whitespace-only prompt makes 0 LLM/Bash calls and keeps history."""
    _make_workspace(tmp_path, monkeypatch)
    history_file = tmp_path / "data" / "history.json"
    history_file.parent.mkdir(parents=True, exist_ok=True)
    history_file.write_text("[]", encoding="utf-8")

    async def _test() -> None:
        with (
            patch("ezcli.llm.urlopen") as spy_urlopen,
            patch("ezcli.application.execute_command") as spy_exec,
        ):
            app = _make_e2e_app()
            async with app.run_test() as pilot:
                prompt_box = app.query_one("#prompt", TextArea)
                initial_result = str(app.query_one("#result", Static).content)

                # Empty, spaces-only, tab/space, and multiline whitespace are ignored.
                await pilot.press("enter")
                await pilot.press("space", "space", "space", "enter")
                prompt_box.load_text(" \t ")
                await pilot.press("enter")
                prompt_box.load_text("\n   \n")
                await pilot.press("enter")
                await pilot.pause()

                assert spy_urlopen.call_count == 0
                assert spy_exec.call_count == 0
                assert _ui_state(app) == UIState.IDLE
                assert app.focused is prompt_box
                assert str(app.query_one("#result", Static).content) == initial_result
                assert json.loads(history_file.read_text(encoding="utf-8")) == []

                # Typing still works immediately in #prompt after ignored whitespace.
                prompt_box.load_text("")
                await pilot.press(*"ls")
                await pilot.pause()
                assert prompt_box.text == "ls"

    asyncio.run(_test())


def test_regression_ui_keyboard_q_modify_blocked_and_cancel_busy_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """UI regression: typing q (BUG-05), Modify re-check & explanation, Esc cancel."""
    _make_workspace(tmp_path, monkeypatch)
    history_file = tmp_path / "data" / "history.json"

    async def _test() -> None:
        responses = iter(
            [
                _ollama_chat_response("echo before-edit"),
                _ollama_chat_response("In dòng chữ before-edit ra màn hình."),
                _ollama_chat_response("chmod 777 alpha.py"),
                _ollama_chat_response("Cấp quyền 777 cho tệp alpha.py."),
                _ollama_chat_response("echo safe-initial"),
            ]
        )
        with patch("ezcli.llm.urlopen", side_effect=lambda *_a, **_k: next(responses)):
            app = _make_e2e_app()
            async with app.run_test() as pilot:
                prompt_box = app.query_one("#prompt", TextArea)

                # BUG-05: typing 'q' inside #prompt must never quit the application.
                await pilot.press(*"query test")
                await pilot.pause()
                assert app.is_running
                assert prompt_box.text == "query test"

                # Generate -> Describe -> Modify -> clears stale explanation, keeps ctx.
                await pilot.press("enter")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert _ui_state(app) == UIState.REVIEW
                assert app._prepared is not None
                assert app._prepared.context is not None
                original_ctx_id = app._prepared.context.context_id

                await pilot.press("d")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert "before-edit ra màn hình" in str(
                    app.query_one("#result", Static).content
                )

                await pilot.press("m")
                await pilot.pause()
                assert isinstance(app.screen, ModifyScreen)
                app.screen.query_one(
                    "#modified-command", Input
                ).value = "echo after-edit"
                await pilot.press("enter")
                await pilot.pause()

                assert _ui_state(app) == UIState.REVIEW
                assert app._prepared is not None
                assert app._prepared.context is not None
                assert app._prepared.context.context_id == original_ctx_id
                assert app._prepared.generated.explanation == ""
                review_after = str(app.query_one("#result", Static).content)
                assert "echo after-edit" in review_after
                assert "before-edit ra màn hình" not in review_after

                # Execute modified command through ConfirmScreen -> real Bash runs it.
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert "after-edit" in str(app.query_one("#result", Static).content)

                # WARNING flow + BUG-12 positive check: Describe + confirm persists
                # explanation and matched_rules into history.json.
                prompt_box.load_text("cap quyen 777")
                await pilot.press("enter")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert _ui_state(app) == UIState.REVIEW
                assert "[WARNING]" in str(app.query_one("#result", Static).content)

                await pilot.press("d")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert "Cấp quyền 777" in str(app.query_one("#result", Static).content)

                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                assert "CẢNH BÁO" in str(app.screen.query_one(Static).content)
                await pilot.press("n")
                await pilot.pause()
                assert _ui_state(app) == UIState.REVIEW

                await pilot.press("e")
                await pilot.pause()
                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert _ui_state(app) == UIState.IDLE

                # WARNING flow + BUG-12 positive check: Describe + confirm persists
                # explanation and matched_rules into history.json.
                prompt_box.load_text("cap quyen 777")
                await pilot.press("enter")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert _ui_state(app) == UIState.REVIEW
                assert "[WARNING]" in str(app.query_one("#result", Static).content)

                await pilot.press("d")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert "Cấp quyền 777" in str(app.query_one("#result", Static).content)

                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                assert "CẢNH BÁO" in str(app.screen.query_one(Static).content)
                await pilot.press("n")
                await pilot.pause()
                assert _ui_state(app) == UIState.REVIEW

                await pilot.press("e")
                await pilot.pause()
                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert _ui_state(app) == UIState.IDLE

                # Modify SAFE -> dangerous command becomes BLOCKED and locks E & M.
                prompt_box.load_text("lenh thu hai")
                await pilot.press("enter")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                await pilot.press("m")
                await pilot.pause()
                assert isinstance(app.screen, ModifyScreen)
                app.screen.query_one(
                    "#modified-command", Input
                ).value = "rm -rf /tmp/fake-target"
                await pilot.press("enter")
                await pilot.pause()

                assert _ui_state(app) == UIState.REVIEW
                assert "[BLOCKED]" in str(app.query_one("#result", Static).content)
                await pilot.press("e")
                await pilot.pause()
                assert not isinstance(app.screen, ConfirmScreen)
                assert "Lệnh bị chặn" in str(app.query_one("#result", Static).content)
                await pilot.press("m")
                await pilot.pause()
                assert not isinstance(app.screen, ModifyScreen)

                # Esc aborts BLOCKED review cleanly without writing a second record.
                await pilot.press("escape")
                await pilot.pause()
                assert _ui_state(app) == UIState.IDLE

                # Cancelling slow GENERATING with Esc ignores stale callback on finish.
                started = threading.Event()
                release = threading.Event()

                def slow_urlopen(
                    *_args: object, **_kwargs: object
                ) -> _FakeHTTPResponse:
                    started.set()
                    release.wait(timeout=5)
                    return _ollama_chat_response("echo stale-late")

                try:
                    with patch("ezcli.llm.urlopen", side_effect=slow_urlopen):
                        prompt_box.load_text("cham qua huy")
                        await pilot.press("enter")
                        assert await _wait_event(started)
                        await pilot.pause()
                        assert _ui_state(app) == UIState.GENERATING

                        await pilot.press("escape")
                        await pilot.pause()
                        assert _ui_state(app) == UIState.IDLE
                        assert app.focused is prompt_box

                        release.set()
                        await asyncio.wait_for(
                            app.workers.wait_for_complete(), timeout=5
                        )
                        await pilot.pause()
                        assert _ui_state(app) == UIState.IDLE
                        assert "echo stale-late" not in str(
                            app.query_one("#result", Static).content
                        )
                finally:
                    release.set()

        saved = json.loads(history_file.read_text(encoding="utf-8"))
        assert len(saved) == 2
        assert saved[0]["command"] == "echo after-edit"
        assert saved[0]["explanation"] is None
        assert saved[1]["command"] == "chmod 777 alpha.py"
        assert saved[1]["safety_level"] == "warning"
        assert saved[1]["explanation"] == "Cấp quyền 777 cho tệp alpha.py."
        assert len(saved[1]["matched_rules"]) >= 1

    asyncio.run(_test())


def test_regression_cross_screen_uc01_history_alias_and_nonfatal_history_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cross-screen E2E: UC01 -> F2 reload -> F3 alias create/reload -> BUG-04."""
    _make_workspace(tmp_path, monkeypatch)
    history_file = tmp_path / "data" / "history.json"

    async def _test() -> None:
        with patch(
            "ezcli.llm.urlopen",
            return_value=_ollama_chat_response("echo from-uc01"),
        ) as mock_urlopen:
            app = _make_e2e_app()
            async with app.run_test() as pilot:
                prompt_box = app.query_one("#prompt", TextArea)

                # 1. Run via UC01 -> writes 1st history record.
                prompt_box.load_text("in tu uc01")
                await pilot.press("enter")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                await pilot.press("e")
                await pilot.pause()
                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert mock_urlopen.call_count == 1
                assert "from-uc01" in str(app.query_one("#result", Static).content)

                # 2. Reload via F2 (HistoryScreen) -> skips Ollama, requires confirm.
                await pilot.press("f2", "down", "enter")
                await pilot.pause()
                assert not isinstance(app.screen, HistoryScreen)
                assert mock_urlopen.call_count == 1
                assert _ui_state(app) == UIState.REVIEW
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert "from-uc01" in str(app.query_one("#result", Static).content)

                # 3. Create and reload alias via F3 (AliasScreen) -> skips Ollama.
                await pilot.press("f3", "n")
                await pilot.pause()
                assert isinstance(app.screen, AliasFormScreen)
                app.screen.query_one("#alias-name", Input).value = "sayhi"
                app.screen.query_one("#alias-command", Input).value = "echo from-alias"
                await pilot.press("enter")
                await pilot.pause()
                assert isinstance(app.screen, AliasScreen)

                await pilot.press("enter")
                await pilot.pause()
                assert not isinstance(app.screen, AliasScreen)
                assert mock_urlopen.call_count == 1
                assert _ui_state(app) == UIState.REVIEW
                assert prompt_box.text == "alias:sayhi"

                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()
                assert "from-alias" in str(app.query_one("#result", Static).content)

                saved = json.loads(history_file.read_text(encoding="utf-8"))
                assert len(saved) == 3
                assert saved[-1]["prompt"] == "alias:sayhi"
                assert saved[-1]["command"] == "echo from-alias"

                # 4. BUG-04: corrupt history.json before confirm Y -> Bash output
                # still displays with warning and corrupt file stays intact.
                await pilot.press("f3", "enter")
                await pilot.pause()
                assert _ui_state(app) == UIState.REVIEW
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)

                corrupt_content = "{corrupt history json"
                history_file.write_text(corrupt_content, encoding="utf-8")

                await pilot.press("y")
                await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                await pilot.pause()

                assert _ui_state(app) == UIState.IDLE
                result_text = str(app.query_one("#result", Static).content)
                assert "Mã thoát: 0" in result_text
                assert "from-alias" in result_text
                assert "Không thể lưu lịch sử thao tác" in result_text
                assert history_file.read_text(encoding="utf-8") == corrupt_content

    asyncio.run(_test())
