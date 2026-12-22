"""Offline unit tests for UC02 HistoryScreen and EZcliApp history integration."""

from __future__ import annotations

import asyncio
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from textual.containers import VerticalScroll
from textual.widget import Widget
from textual.widgets import Input, OptionList, Static, TextArea

from ezcli.application import CommandService, PreparedCommand
from ezcli.domain.models import (
    EnvironmentContext,
    ExecutionResult,
    ExecutionStatus,
    GeneratedCommand,
    SafetyLevel,
    SafetyResult,
)
from ezcli.llm import LLMResult
from ezcli.storage import (
    ConfigStore,
    HistoryRecord,
    HistoryRecorder,
    HistoryService,
    HistoryStore,
    JsonStore,
    StorageErrorCode,
    StorageReadError,
    build_history_record,
    create_history_recorder,
)
from ezcli.tui import (
    EMPTY_HISTORY_MESSAGE,
    MISSING_HISTORY_MESSAGE,
    NO_MATCH_HISTORY_MESSAGE,
    ConfirmScreen,
    EZcliApp,
    HistoryScreen,
    ModifyScreen,
    UIState,
)


class _FakeLLM:
    """Offline LLM double; fails tests if called when reload should skip Ollama."""

    def __init__(self, command: str = "echo ok") -> None:
        self.command = command
        self.generate_calls = 0

    def generate(
        self,
        prompt: str,
        context: dict[str, str] | None = None,
    ) -> LLMResult:
        _ = prompt, context
        self.generate_calls += 1
        return LLMResult(success=True, content=self.command)

    def explain(self, command: str) -> LLMResult:
        return LLMResult(success=True, content=f"Giải thích {command}")


def _make_recorder(tmp_path: Path, filename: str = "history.json") -> HistoryRecorder:
    return create_history_recorder(
        JsonStore(),
        config_path=tmp_path / "config.json",
        history_path=tmp_path / filename,
    )


def _record_entry(
    recorder: HistoryRecorder,
    *,
    prompt: str,
    command: str,
    cwd: Path,
    minutes_offset: int = 0,
    stdout: str | None = "out\n",
    stderr: str | None = "",
    exit_code: int | None = 0,
    status: ExecutionStatus = ExecutionStatus.SUCCESS,
    safety_level: SafetyLevel = SafetyLevel.SAFE,
    explanation: str | None = None,
) -> HistoryRecord:
    captured = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC) + timedelta(
        minutes=minutes_offset
    )
    context = EnvironmentContext(
        context_id=str(uuid.uuid4()),
        working_directory=str(cwd),
        current_shell="/bin/bash",
        os_distribution="Ubuntu 24.04",
        git_branch="dev",
        captured_at=captured,
    )
    duration = (
        15 if status in {ExecutionStatus.SUCCESS, ExecutionStatus.FAILED} else None
    )
    result = ExecutionResult(
        status=status,
        safety=SafetyResult(level=safety_level),
        stdout=stdout or "",
        stderr=stderr or "",
        exit_code=exit_code,
        execution_duration_ms=duration,
    )
    cfg_path = recorder.history.path.parent / "config.json"
    config = ConfigStore(JsonStore(), cfg_path)
    loaded_cfg = config.load()
    record = build_history_record(
        prompt=prompt,
        command=command,
        explanation=explanation,
        context=context,
        result=result,
        config_id=loaded_cfg.config_id,
        model_name=loaded_cfg.model_name,
        recorded_at=captured + timedelta(seconds=1),
    )
    return recorder.history.append(record)


def _ui_state(app: EZcliApp) -> UIState:
    return app.state


def _focused(screen: HistoryScreen) -> Widget | None:
    return screen.focused


def test_empty_history_via_slash_and_f2_preserves_draft_and_file_absence(
    tmp_path: Path,
) -> None:
    """PA04 TC-05 / PA02 UC02 2a: empty history shows message without creating file."""

    async def _test() -> None:
        recorder = _make_recorder(tmp_path)
        app = EZcliApp(
            service=CommandService(llm_client=_FakeLLM(), history_recorder=recorder)
        )
        history_path = tmp_path / "history.json"

        async with app.run_test() as pilot:
            await pilot.press(*"/history", "enter")
            await pilot.pause()

            assert isinstance(app.screen, HistoryScreen)
            status = app.screen.query_one("#history-status", Static)
            assert status.display is True
            assert EMPTY_HISTORY_MESSAGE in str(status.content)
            assert app.screen.query_one("#history-list", OptionList).display is False
            assert not history_path.exists()

            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, HistoryScreen)
            assert _ui_state(app) == UIState.IDLE
            prompt = app.query_one("#prompt", TextArea)
            assert app.focused is prompt
            assert prompt.text == ""

            # Opening via F2 keeps unsent prompt text intact when closing with Esc.
            await pilot.press(*"draft text", "f2")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)

            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, HistoryScreen)
            assert prompt.text == "draft text"
            assert app.focused is prompt

    asyncio.run(_test())


def test_history_list_newest_first_fields_detail_and_keyboard_navigation(
    tmp_path: Path,
) -> None:
    """PA04 TC-05 / UC02: newest first, required fields, detail updates on arrows."""

    async def _test() -> None:
        recorder = _make_recorder(tmp_path)
        dir_old = tmp_path / "old"
        dir_mid = tmp_path / "mid"
        dir_new = tmp_path / "new"
        for folder in (dir_old, dir_mid, dir_new):
            folder.mkdir()

        older = _record_entry(
            recorder,
            prompt="tao thu muc ab",
            command="mkdir ab",
            cwd=dir_old,
            minutes_offset=0,
            stdout="",
            stderr="",
            exit_code=0,
        )
        middle = _record_entry(
            recorder,
            prompt="doc tep thieu",
            command="cat missing.txt",
            cwd=dir_mid,
            minutes_offset=5,
            stdout="",
            stderr="cat: missing.txt: No such file\n",
            exit_code=1,
            status=ExecutionStatus.FAILED,
        )
        newest = _record_entry(
            recorder,
            prompt="liet ke tep",
            command="ls -la",
            cwd=dir_new,
            minutes_offset=10,
            stdout="alpha.py\nbeta.py\n",
            stderr="",
            exit_code=0,
            explanation="Liệt kê toàn bộ tệp trong thư mục.",
        )

        app = EZcliApp(
            service=CommandService(llm_client=_FakeLLM(), history_recorder=recorder)
        )
        async with app.run_test() as pilot:
            await pilot.press("f2")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)

            option_list = app.screen.query_one("#history-list", OptionList)
            ids = [
                str(option_list.get_option_at_index(i).id)
                for i in range(option_list.option_count)
            ]
            assert ids == [newest.history_id, middle.history_id, older.history_id]

            first_row = str(option_list.get_option_at_index(0).prompt)
            assert "Status: success" in first_row
            assert "[SAFE]" in first_row
            assert "Exit Code: 0" in first_row
            assert "liet ke tep" in first_row
            assert "ls -la" in first_row

            detail_text = str(app.screen.query_one("#history-detail", Static).content)
            assert "alpha.py" in detail_text
            assert str(dir_new) in detail_text
            assert "Liệt kê toàn bộ tệp" in detail_text

            # Down from filter moves focus into list; second Down moves to middle entry.
            filter_input = app.screen.query_one("#history-filter", Input)
            assert _focused(app.screen) is filter_input
            await pilot.press("down")
            await pilot.pause()
            assert _focused(app.screen) is option_list
            assert option_list.highlighted == 0

            await pilot.press("down")
            await pilot.pause()
            assert option_list.highlighted == 1
            detail_mid = str(app.screen.query_one("#history-detail", Static).content)
            assert "No such file" in detail_mid
            assert "Mã thoát: 1" in detail_mid
            assert str(dir_mid) in detail_mid

            # Up back to row 0, then Up again returns focus to filter input.
            await pilot.press("up", "up")
            await pilot.pause()
            assert _focused(app.screen) is filter_input

            # Tab toggles cleanly between filter input and history list.
            await pilot.press("tab")
            await pilot.pause()
            assert _focused(app.screen) is option_list
            await pilot.press("tab")
            await pilot.pause()
            assert _focused(app.screen) is filter_input

    asyncio.run(_test())


def test_fuzzy_search_no_match_and_clear_restores_list(tmp_path: Path) -> None:
    """PA04 TC-06: fuzzy match works, unmatched query shows notice, clear restores."""

    async def _test() -> None:
        recorder = _make_recorder(tmp_path)
        _record_entry(
            recorder,
            prompt="tạo thư mục ab",
            command="mkdir ab",
            cwd=tmp_path,
            minutes_offset=0,
        )
        _record_entry(
            recorder,
            prompt="tạo tệp khn",
            command="touch khn.txt",
            cwd=tmp_path,
            minutes_offset=5,
        )
        _record_entry(
            recorder,
            prompt="tìm tất cả tệp python",
            command='find . -name "*.py"',
            cwd=tmp_path,
            minutes_offset=10,
        )

        app = EZcliApp(
            service=CommandService(llm_client=_FakeLLM(), history_recorder=recorder)
        )
        async with app.run_test() as pilot:
            await pilot.press(*"/history", "enter")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)

            filter_input = app.screen.query_one("#history-filter", Input)
            option_list = app.screen.query_one("#history-list", OptionList)
            status = app.screen.query_one("#history-status", Static)

            assert option_list.option_count == 3

            # Type unmatched query (including q/e/m/d/a) via real keyboard presses.
            await pilot.press(*"qemda", "space", *"docker")
            await pilot.pause()
            assert app.is_running
            assert isinstance(app.screen, HistoryScreen)
            assert filter_input.value == "qemda docker"
            assert option_list.display is False
            assert status.display is True
            assert NO_MATCH_HISTORY_MESSAGE in str(status.content)

            # Clearing filter restores all entries.
            filter_input.value = ""
            await pilot.pause()
            assert status.display is False
            assert option_list.display is True
            assert option_list.option_count == 3

            # Accentless / minor typo fuzzy query matches the Vietnamese Python entry.
            await pilot.press(*"tim", "space", *"tep", "space", *"pythn")
            await pilot.pause()
            assert option_list.option_count == 1
            matched_row = str(option_list.get_option_at_index(0).prompt)
            assert 'find . -name "*.py"' in matched_row

            # Ctrl+Q exits cleanly even from inside HistoryScreen.
            await pilot.press("ctrl+q")
            await pilot.pause()
            assert not app.is_running

    asyncio.run(_test())


def test_reload_safe_entry_enters_review_with_fresh_context_and_requires_confirm(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """UC02 reload: uses prepare_existing_command (no LLM), fresh cwd, ConfirmScreen."""

    async def _test() -> None:
        old_dir = tmp_path / "old_dir"
        new_dir = tmp_path / "new_dir"
        old_dir.mkdir()
        new_dir.mkdir()

        recorder = _make_recorder(tmp_path)
        _record_entry(
            recorder,
            prompt="in thu muc",
            command="pwd",
            cwd=old_dir,
            minutes_offset=0,
        )
        fake_llm = _FakeLLM("echo should-not-run")
        app = EZcliApp(
            service=CommandService(llm_client=fake_llm, history_recorder=recorder)
        )

        monkeypatch.chdir(new_dir)
        async with app.run_test() as pilot:
            with patch("ezcli.application.execute_command") as mock_execute:
                await pilot.press("f2")
                await pilot.pause()
                assert isinstance(app.screen, HistoryScreen)

                # Down to list, Enter to reload.
                await pilot.press("down", "enter")
                await pilot.pause()

                assert not isinstance(app.screen, HistoryScreen)
                assert fake_llm.generate_calls == 0
                mock_execute.assert_not_called()
                assert _ui_state(app) == UIState.REVIEW
                assert app._prepared is not None
                assert app._prepared.generated.command == "pwd"
                assert app._prepared.generated.prompt == "in thu muc"
                assert app._prepared.context is not None
                assert app._prepared.context.working_directory == str(new_dir)

                # Execution still requires explicit ConfirmScreen + Y.
                mock_execute.return_value = ExecutionResult(
                    status=ExecutionStatus.SUCCESS,
                    safety=app._prepared.safety,
                    stdout=f"{new_dir}\n",
                    stderr="",
                    exit_code=0,
                    execution_duration_ms=4,
                )
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)

                await pilot.press("y")
                await app.workers.wait_for_complete()
                await pilot.pause()

                mock_execute.assert_called_once()
                assert mock_execute.call_args.kwargs["cwd"] == new_dir
                assert _ui_state(app) == UIState.IDLE
                assert len(app.history_service.list_entries()) == 2

    asyncio.run(_test())


def test_reload_dangerous_entry_rechecks_safety_and_locks_execute_and_modify(
    tmp_path: Path,
) -> None:
    """Reloaded command matching a BLOCKED rule cannot be executed or modified."""

    async def _test() -> None:
        recorder = _make_recorder(tmp_path)
        _record_entry(
            recorder,
            prompt="xoa toan bo",
            command="rm -rf /tmp/demo",
            cwd=tmp_path,
            stdout=None,
            stderr=None,
            exit_code=None,
            status=ExecutionStatus.CANCELLED,
            safety_level=SafetyLevel.SAFE,
        )
        app = EZcliApp(
            service=CommandService(llm_client=_FakeLLM(), history_recorder=recorder)
        )

        async with app.run_test() as pilot:
            with patch("ezcli.application.execute_command") as mock_execute:
                await pilot.press("f2")
                await pilot.pause()
                await pilot.press("down", "enter")
                await pilot.pause()

                assert _ui_state(app) == UIState.REVIEW
                assert app._prepared is not None
                assert app._prepared.safety.level == SafetyLevel.BLOCKED
                actions_text = str(app.query_one("#actions", Static).content)
                assert "[E]" not in actions_text
                assert "[M]" not in actions_text

                await pilot.press("e")
                await pilot.pause()
                assert not isinstance(app.screen, ConfirmScreen)
                assert (
                    "lệnh bị chặn và không thể thực thi"
                    in str(app.query_one("#result", Static).content).lower()
                )

                await pilot.press("m")
                await pilot.pause()
                assert not isinstance(app.screen, ModifyScreen)
                mock_execute.assert_not_called()

    asyncio.run(_test())


def test_open_history_from_review_and_escape_preserves_prepared_state(
    tmp_path: Path,
) -> None:
    """Pressing F2 from REVIEW and hitting Esc preserves the active PreparedCommand."""

    async def _test() -> None:
        recorder = _make_recorder(tmp_path)
        _record_entry(
            recorder,
            prompt="old prompt",
            command="echo old",
            cwd=tmp_path,
        )
        app = EZcliApp(
            service=CommandService(llm_client=_FakeLLM(), history_recorder=recorder)
        )
        current = PreparedCommand(
            generated=GeneratedCommand(prompt="current", command="ls -la"),
            safety=SafetyResult(level=SafetyLevel.SAFE),
        )

        async with app.run_test() as pilot:
            app._show_result(current)
            assert _ui_state(app) == UIState.REVIEW

            await pilot.press("f2")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)

            # Main screen shortcuts must not fire while HistoryScreen is open.
            stack_depth = len(app.screen_stack)
            await pilot.press("f2")
            await pilot.pause()
            assert len(app.screen_stack) == stack_depth

            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, HistoryScreen)
            assert _ui_state(app) == UIState.REVIEW
            assert app._prepared is current

    asyncio.run(_test())


def test_f2_is_locked_while_background_workers_or_confirm_modal_are_active(
    tmp_path: Path,
) -> None:
    """ui_contract.md §1: F2 is locked in GENERATING, EXPLAINING, EXECUTING, modals."""

    async def _test() -> None:
        recorder = _make_recorder(tmp_path)
        app = EZcliApp(
            service=CommandService(llm_client=_FakeLLM(), history_recorder=recorder)
        )
        gen_started = threading.Event()
        gen_release = threading.Event()
        exp_started = threading.Event()
        exp_release = threading.Event()
        exe_started = threading.Event()
        exe_release = threading.Event()

        context = EnvironmentContext(
            context_id=str(uuid.uuid4()),
            working_directory=str(tmp_path),
            current_shell="/bin/bash",
            os_distribution="Ubuntu 24.04",
            git_branch=None,
            captured_at=datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC),
        )
        prepared = PreparedCommand(
            generated=GeneratedCommand(prompt="slow prompt", command="echo ready"),
            safety=SafetyResult(level=SafetyLevel.SAFE),
            context=context,
        )

        def slow_prepare(prompt: str) -> PreparedCommand:
            _ = prompt
            gen_started.set()
            gen_release.wait(timeout=5)
            return prepared

        def slow_explain(command: str) -> str:
            _ = command
            exp_started.set()
            exp_release.wait(timeout=5)
            return "In chữ ready."

        def slow_execute(*args: object, **kwargs: object) -> ExecutionResult:
            _ = args, kwargs
            exe_started.set()
            exe_release.wait(timeout=5)
            return ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                safety=prepared.safety,
                stdout="ready\n",
                stderr="",
                exit_code=0,
                execution_duration_ms=3,
            )

        async with app.run_test() as pilot:
            # 1. GENERATING: F2 locked.
            with patch.object(app.service, "prepare_command", side_effect=slow_prepare):
                app._handle_generation("slow prompt")
                await asyncio.to_thread(gen_started.wait, 5)
                assert _ui_state(app) == UIState.GENERATING

                await pilot.press("f2")
                await pilot.pause()
                assert not isinstance(app.screen, HistoryScreen)

                gen_release.set()
                await app.workers.wait_for_complete()
                await pilot.pause()

            # 2. EXPLAINING: F2 locked.
            with patch.object(app.service, "explain_command", side_effect=slow_explain):
                await pilot.press("d")
                await asyncio.to_thread(exp_started.wait, 5)
                assert _ui_state(app) == UIState.EXPLAINING

                await pilot.press("f2")
                await pilot.pause()
                assert not isinstance(app.screen, HistoryScreen)

                exp_release.set()
                await app.workers.wait_for_complete()
                await pilot.pause()

            # 3. ConfirmScreen open: F2 locked.
            await pilot.press("e")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)
            await pilot.press("f2")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)

            # 4. EXECUTING: F2 locked.
            with patch("ezcli.application.execute_command", side_effect=slow_execute):
                await pilot.press("y")
                await asyncio.to_thread(exe_started.wait, 5)
                assert _ui_state(app) == UIState.EXECUTING

                await pilot.press("f2")
                await pilot.pause()
                assert not isinstance(app.screen, HistoryScreen)

                exe_release.set()
                await app.workers.wait_for_complete()
                await pilot.pause()

            assert _ui_state(app) == UIState.IDLE

    asyncio.run(_test())


def test_corrupt_history_json_shows_error_keeps_file_and_allows_escape(
    tmp_path: Path,
) -> None:
    """NFR-07: malformed history.json shows error, keeps file intact, Esc recovers."""

    async def _test() -> None:
        bad_file = tmp_path / "history.json"
        bad_file.write_text("{broken json", encoding="utf-8")
        service = HistoryService(HistoryStore(JsonStore(), bad_file))
        app = EZcliApp(
            service=CommandService(
                llm_client=_FakeLLM(),
                history_recorder=_make_recorder(tmp_path),
            ),
            history_service=service,
        )

        async with app.run_test() as pilot:
            await pilot.press("f2")
            await pilot.pause()

            assert isinstance(app.screen, HistoryScreen)
            status = app.screen.query_one("#history-status", Static)
            assert status.display is True
            assert "Không thể đọc lịch sử" in str(status.content)
            assert bad_file.read_text(encoding="utf-8") == "{broken json"

            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, HistoryScreen)
            assert app.is_running
            assert _ui_state(app) == UIState.IDLE

            # Main screen remains usable after closing the error screen.
            await pilot.press(*"ls")
            await pilot.pause()
            assert app.query_one("#prompt", TextArea).text == "ls"

    asyncio.run(_test())


def test_history_screen_handles_brackets_and_safety_storage_error_on_reload(
    tmp_path: Path,
) -> None:
    """Bracketed strings render safely; safety StorageError on reload does not crash."""

    async def _test() -> None:
        recorder = _make_recorder(tmp_path)
        _record_entry(
            recorder,
            prompt="check [a]",
            command="[ -f a.txt ] && echo [ok]",
            cwd=tmp_path,
            stdout="[ok]\n",
            stderr="[warn]\n",
        )
        app = EZcliApp(
            service=CommandService(llm_client=_FakeLLM(), history_recorder=recorder)
        )

        async with app.run_test() as pilot:
            await pilot.press("f2")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)

            detail = str(app.screen.query_one("#history-detail", Static).content)
            assert "[ -f a.txt ] && echo [ok]" in detail
            assert "[ok]" in detail
            assert "[warn]" in detail

            err = StorageReadError(
                StorageErrorCode.JSON_MALFORMED,
                tmp_path / "safety_rules.json",
                "bad json",
            )
            with patch.object(app.service, "prepare_existing_command", side_effect=err):
                await pilot.press("down", "enter")
                await pilot.pause()

            assert not isinstance(app.screen, HistoryScreen)
            assert app.is_running
            assert _ui_state(app) == UIState.IDLE
            assert app.focused is app.query_one("#prompt")
            assert "Không thể kiểm tra an toàn" in str(
                app.query_one("#result", Static).content
            )

    asyncio.run(_test())


def test_page_down_and_page_up_scroll_detail_without_moving_list_selection(
    tmp_path: Path,
) -> None:
    """PgDn/PgUp scrolls detail pane while list is focused without moving selection."""

    async def _test() -> None:
        recorder = _make_recorder(tmp_path)
        long_stdout = "\n".join(f"line {idx}" for idx in range(1, 101)) + "\n"
        for i in range(10):
            _record_entry(
                recorder,
                prompt=f"in dong dai {i}",
                command=f"echo item-{i}",
                cwd=tmp_path,
                minutes_offset=i,
                stdout=long_stdout,
            )

        app = EZcliApp(
            service=CommandService(llm_client=_FakeLLM(), history_recorder=recorder)
        )

        async with app.run_test(size=(100, 40)) as pilot:
            await pilot.press("f2")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)

            option_list = app.screen.query_one("#history-list", OptionList)
            detail_scroll = app.screen.query_one(
                "#history-detail-scroll", VerticalScroll
            )

            await pilot.press("down")
            await pilot.pause()
            assert _focused(app.screen) is option_list
            assert option_list.highlighted == 0
            assert detail_scroll.max_scroll_y > 0
            assert detail_scroll.scroll_y == 0

            await pilot.press("pagedown")
            await pilot.pause()
            assert option_list.highlighted == 0
            scrolled_y = detail_scroll.scroll_y
            assert scrolled_y > 0

            await pilot.press("pageup")
            await pilot.pause()
            assert option_list.highlighted == 0
            assert detail_scroll.scroll_y < scrolled_y

            # Selection on a later row also stays anchored while scrolling details.
            await pilot.press("down", "pagedown")
            await pilot.pause()
            assert option_list.highlighted == 1
            assert detail_scroll.scroll_y > 0

    asyncio.run(_test())


def test_missing_record_after_store_change_refreshes_and_does_not_reload(
    tmp_path: Path,
) -> None:
    """Disappeared records must not reload from stale cache; list refreshes cleanly."""

    async def _test() -> None:
        # Case 1: history.json deleted completely while HistoryScreen is open.
        recorder = _make_recorder(tmp_path)
        old_record = _record_entry(
            recorder,
            prompt="chay lenh cu",
            command="echo old",
            cwd=tmp_path,
        )
        history_file = recorder.history.path
        service = CommandService(llm_client=_FakeLLM(), history_recorder=recorder)
        app = EZcliApp(service=service)

        async with app.run_test() as pilot:
            await pilot.press("f2", "down")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)

            history_file.unlink()
            assert app.history_service.get_entry(old_record.history_id) is None

            with patch.object(
                app.service,
                "prepare_existing_command",
                wraps=app.service.prepare_existing_command,
            ) as spy_prepare:
                await pilot.press("enter")
                await pilot.pause()

            assert spy_prepare.call_count == 0
            assert isinstance(app.screen, HistoryScreen)
            assert _ui_state(app) == UIState.IDLE
            option_list = app.screen.query_one("#history-list", OptionList)
            status = app.screen.query_one("#history-status", Static)
            assert option_list.display is False
            assert status.display is True
            assert MISSING_HISTORY_MESSAGE in str(status.content)
            assert EMPTY_HISTORY_MESSAGE in str(status.content)
            assert _focused(app.screen) is app.screen.query_one("#history-filter")

            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, HistoryScreen)
            assert _ui_state(app) == UIState.IDLE

        # Case 2: one record evicted while filtered; remaining matches stay available.
        sub_dir = tmp_path / "partial"
        sub_dir.mkdir()
        recorder2 = _make_recorder(sub_dir)
        evicted = _record_entry(
            recorder2,
            prompt="echo bi day ra",
            command="echo evicted",
            cwd=sub_dir,
            minutes_offset=0,
        )
        kept = _record_entry(
            recorder2,
            prompt="echo con lai",
            command="echo keep",
            cwd=sub_dir,
            minutes_offset=5,
        )
        app2 = EZcliApp(
            service=CommandService(llm_client=_FakeLLM(), history_recorder=recorder2)
        )

        async with app2.run_test() as pilot:
            await pilot.press("f2")
            await pilot.pause()
            assert isinstance(app2.screen, HistoryScreen)

            await pilot.press(*"echo")
            await pilot.pause()
            # Move to list and highlight the older "evicted" row (index 1).
            await pilot.press("down", "down")
            await pilot.pause()
            option_list2 = app2.screen.query_one("#history-list", OptionList)
            assert option_list2.highlighted == 1

            # Replace store on disk so only `kept` remains.
            recorder2.history.path.unlink()
            recorder2.history.append(kept)
            assert app2.history_service.get_entry(evicted.history_id) is None

            with patch.object(
                app2.service,
                "prepare_existing_command",
                wraps=app2.service.prepare_existing_command,
            ) as spy_prepare2:
                await pilot.press("enter")
                await pilot.pause()

            assert spy_prepare2.call_count == 0
            assert isinstance(app2.screen, HistoryScreen)
            assert _ui_state(app2) == UIState.IDLE
            status2 = app2.screen.query_one("#history-status", Static)
            assert status2.display is True
            assert MISSING_HISTORY_MESSAGE in str(status2.content)
            assert option_list2.display is True
            assert option_list2.option_count == 1
            assert "echo keep" in str(
                app2.screen.query_one("#history-detail", Static).content
            )

            # Pressing Enter now reloads the remaining refreshed record cleanly.
            await pilot.press("enter")
            await pilot.pause()
            assert not isinstance(app2.screen, HistoryScreen)
            assert _ui_state(app2) == UIState.REVIEW
            assert "echo keep" in str(app2.query_one("#result", Static).content)

    asyncio.run(_test())
