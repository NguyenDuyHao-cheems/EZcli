"""Unit tests for the EZcliApp TUI flow and modals.

All tests run offline without launching a real terminal or calling Ollama.
"""

from __future__ import annotations

import asyncio
import threading
import uuid
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from textual.widgets import Input, Static, TextArea

from ezcli.application import CommandService, PreparedCommand
from ezcli.context import format_shell_path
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
    HistoryRecorder,
    StorageErrorCode,
    StorageReadError,
    create_history_recorder,
)
from ezcli.tui import (
    OLLAMA_UNAVAILABLE_MESSAGE,
    ConfirmScreen,
    EZcliApp,
    HistoryScreen,
    ModifyScreen,
    UIState,
)
from ezcli.tui.commands import SLASH_COMMANDS

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_prepared(
    prompt: str = "list files",
    command: str = "ls -la",
    level: SafetyLevel = SafetyLevel.SAFE,
    reasons: tuple[str, ...] = (),
    explanation: str = "",
    context: EnvironmentContext | None = None,
) -> PreparedCommand:
    snapshot = context or EnvironmentContext(
        context_id=str(uuid.uuid4()),
        working_directory=str(Path.cwd()),
        current_shell="/bin/bash",
        os_distribution="Ubuntu 24.04",
        git_branch=None,
        captured_at=datetime.now().astimezone(),
    )
    return PreparedCommand(
        generated=GeneratedCommand(
            prompt=prompt,
            command=command,
            explanation=explanation,
        ),
        safety=SafetyResult(level=level, reasons=reasons),
        context=snapshot,
    )


def _recorder(tmp_path: Path, history_name: str = "history.json") -> HistoryRecorder:
    """PA03 history recorder whose config and history live under tmp_path."""
    return create_history_recorder(
        config_path=tmp_path / "config.json",
        history_path=tmp_path / history_name,
    )


def _isolated_app(tmp_path: Path) -> EZcliApp:
    """Create an EZcliApp backed by temporary history files."""
    service = CommandService(history_recorder=_recorder(tmp_path))
    return EZcliApp(service=service)


def _ui_state(app: EZcliApp) -> UIState:
    return app.state


# ---------------------------------------------------------------------------
# Initial state & basic input tests
# ---------------------------------------------------------------------------


def test_initial_state_shows_keyboard_actions() -> None:
    """When the TUI starts, the keyboard action hint is visible."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            actions = app.query_one("#actions", Static)
            action_text = str(actions.content).lower()
            assert "xecute" in action_text
            assert "odify" in action_text
            assert "escribe" in action_text
            assert "bort" in action_text

    asyncio.run(_test())


def test_initial_state_result_placeholder() -> None:
    """When the TUI starts, the result widget displays initial placeholder text."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            result_widget = app.query_one("#result", Static)
            assert result_widget is not None

    asyncio.run(_test())


def test_empty_prompt_does_not_generate() -> None:
    """Submitting an empty prompt does not create a prepared command."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            app.on_input_submitted(Input.Submitted(Input(), ""))
            assert app._prepared is None

    asyncio.run(_test())


def test_whitespace_prompt_is_ignored_without_llm_or_history(tmp_path: Path) -> None:
    """PA04 TC-10: whitespace-only prompt does not call LLM or touch history."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            with (
                patch.object(app.service, "prepare_command") as mock_prepare,
                patch("ezcli.application.execute_command") as mock_execute,
            ):
                await pilot.press("space", "space", "space", "enter")
                await pilot.pause()

            mock_prepare.assert_not_called()
            mock_execute.assert_not_called()
            assert app._prepared is None
            assert app._state == UIState.IDLE
            assert app.focused is app.query_one("#prompt")
            assert not (tmp_path / "history.json").exists()

    asyncio.run(_test())


def test_typing_q_in_prompt_does_not_exit_app(tmp_path: Path) -> None:
    """BUG-05: typing 'q' and action letters in prompt inserts text normally."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            await pilot.press(*"qemda query")
            await pilot.pause()

            prompt = app.query_one("#prompt", TextArea)
            assert app.is_running
            assert prompt.text == "qemda query"

    asyncio.run(_test())


def test_ctrl_q_exits_app(tmp_path: Path) -> None:
    """Ctrl+Q exits the application even while prompt has focus."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            await pilot.press("ctrl+q")
            await pilot.pause()
            assert not app.is_running

    asyncio.run(_test())


def test_abort_action_resets_prepared_command() -> None:
    """Pressing Abort resets the prepared command and enables prompt input."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            app._prepared = _make_prepared()
            app.query_one("#prompt").disabled = True
            app.action_abort_action()

            assert app._prepared is None
            assert app._state == UIState.IDLE
            assert app.query_one("#prompt").disabled is False
            result_text = str(app.query_one("#result", Static).content)
            assert "hủy" in result_text.lower()

    asyncio.run(_test())


# ---------------------------------------------------------------------------
# Safety display, BLOCKED restrictions, and Modify tests
# ---------------------------------------------------------------------------


def test_show_result_disables_prompt_for_safe_command() -> None:
    """Displaying a safe prepared command disables prompt and shows [SAFE]."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            prepared = _make_prepared(command="ls -la", level=SafetyLevel.SAFE)
            app._show_result(prepared)

            assert app._prepared is prepared
            assert app.query_one("#prompt").disabled is True
            result_text = str(app.query_one("#result", Static).content)
            assert "[SAFE]" in result_text
            assert "ls -la" in result_text

    asyncio.run(_test())


def test_show_result_displays_warning_label_and_reasons() -> None:
    """BUG-07: WARNING command displays explicit label and warning reasons."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            prepared = _make_prepared(
                command="chmod 777 script.sh",
                level=SafetyLevel.WARNING,
                reasons=("Cấp toàn quyền gây rủi ro bảo mật.",),
            )
            app._show_result(prepared)

            result_text = str(app.query_one("#result", Static).content)
            actions_text = str(app.query_one("#actions", Static).content)
            assert "[WARNING]" in result_text
            assert "Lý do cảnh báo:" in result_text
            assert "Cấp toàn quyền gây rủi ro bảo mật." in result_text
            assert "[E]xecute" in actions_text
            assert "[M]odify" in actions_text

    asyncio.run(_test())


def test_show_result_displays_blocked_command() -> None:
    """BUG-07: BLOCKED command shows [BLOCKED], reason, and hides Execute/Modify."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            prepared = _make_prepared(
                command="rm -rf /",
                level=SafetyLevel.BLOCKED,
                reasons=("Root deletion",),
            )
            app._show_result(prepared)

            assert app._prepared is prepared
            assert app.query_one("#prompt").disabled is True
            result_text = str(app.query_one("#result", Static).content)
            actions_text = str(app.query_one("#actions", Static).content)
            assert "[BLOCKED]" in result_text
            assert "rm -rf /" in result_text
            assert "Root deletion" in result_text
            assert "[E]" not in actions_text
            assert "[M]" not in actions_text
            assert "[D]escribe" in actions_text

    asyncio.run(_test())


def test_blocked_command_denies_execute_and_modify_but_allows_describe(
    tmp_path: Path,
) -> None:
    """PA04 TC-03 / PA02 UC01 6b: BLOCKED locks E/M and keeps reason on Describe."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            prepared = _make_prepared(
                command="rm -rf /",
                level=SafetyLevel.BLOCKED,
                reasons=("Recursive deletion can destroy data.",),
            )
            app._show_result(prepared)

            with (
                patch("ezcli.application.execute_command") as mock_execute,
                patch.object(
                    app.service,
                    "explain_command",
                    return_value="Xóa đệ quy toàn bộ thư mục gốc.",
                ),
            ):
                await pilot.press("e")
                await pilot.pause()
                assert not isinstance(app.screen, ConfirmScreen)
                mock_execute.assert_not_called()
                assert (
                    "lệnh bị chặn và không thể thực thi"
                    in str(app.query_one("#result", Static).content).lower()
                )

                await pilot.press("m")
                await pilot.pause()
                assert not isinstance(app.screen, ModifyScreen)

                await pilot.press("d")
                await app.workers.wait_for_complete()
                await pilot.pause()

            result_text = str(app.query_one("#result", Static).content)
            assert "[BLOCKED]" in result_text
            assert "Recursive deletion can destroy data." in result_text
            assert "Xóa đệ quy toàn bộ thư mục gốc." in result_text
            assert app._prepared is not None
            assert (
                app._prepared.generated.explanation == "Xóa đệ quy toàn bộ thư mục gốc."
            )

    asyncio.run(_test())


def test_show_result_displays_shell_style_directory() -> None:
    """_show_result displays current directory in shell zsh/fish style with ❯."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            prepared = _make_prepared(command="ls -la", level=SafetyLevel.SAFE)
            app._show_result(prepared)

            result_text = str(app.query_one("#result", Static).content)
            assert "Thư mục hiện tại:" in result_text
            assert "❯" in result_text

    asyncio.run(_test())


def test_edit_and_confirm_reuse_generation_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    original = tmp_path / "original"
    original.mkdir()

    async def _test() -> None:
        app = EZcliApp(service=CommandService(history_recorder=_recorder(tmp_path)))
        async with app.run_test() as pilot:
            monkeypatch.chdir(original)
            with patch.object(
                app.service._llm_client,
                "generate",
                return_value=LLMResult(success=True, content="pwd"),
            ):
                prepared = app.service.prepare_command("current directory")
            assert prepared.context is not None
            assert prepared.context.working_directory == str(original)
            monkeypatch.chdir(tmp_path)
            app._show_result(prepared)
            app._on_modified("pwd -P")
            assert app._prepared is not None
            assert app._prepared.context is prepared.context
            assert format_shell_path(original) in str(
                app.query_one("#result", Static).content
            )

            result = ExecutionResult(ExecutionStatus.SUCCESS, prepared.safety)
            with patch(
                "ezcli.application.execute_command", return_value=result
            ) as execute:
                app._on_confirmation(False)
                execute.assert_not_called()
                app._on_confirmation(True)
                await app.workers.wait_for_complete()
                await pilot.pause()
                execute.assert_called_once_with(
                    "pwd -P",
                    confirmed=True,
                    confirmed_safety=prepared.safety,
                    cwd=original,
                )

    asyncio.run(_test())


def test_modify_clears_explanation_and_rechecks_to_blocked(tmp_path: Path) -> None:
    """Modifying a SAFE command into a BLOCKED one clears explanation and locks E/M."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            prepared = _make_prepared(
                command="ls -la",
                level=SafetyLevel.SAFE,
                explanation="Liệt kê tệp.",
            )
            app._show_result(prepared)

            await pilot.press("m")
            await pilot.pause()
            assert isinstance(app.screen, ModifyScreen)

            # Pressing Esc returns to REVIEW unchanged.
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, ModifyScreen)
            assert app._state == UIState.REVIEW
            assert app._prepared is not None
            assert app._prepared.generated.explanation == "Liệt kê tệp."

            # Editing into a dangerous command clears explanation and blocks execution.
            with patch.object(
                app.service,
                "update_prepared_command",
                wraps=app.service.update_prepared_command,
            ) as spy_update:
                await pilot.press("m")
                await pilot.pause()
                assert isinstance(app.screen, ModifyScreen)
                app.screen.query_one(
                    "#modified-command", Input
                ).value = "rm -rf /tmp/demo"
                await pilot.press("enter")
                await pilot.pause()

            spy_update.assert_called_once_with(prepared, "rm -rf /tmp/demo")
            assert app._prepared is not None
            assert app._prepared.context is prepared.context
            assert app._prepared.generated.command == "rm -rf /tmp/demo"
            assert app._prepared.generated.explanation == ""
            assert app._prepared.safety.level == SafetyLevel.BLOCKED
            assert "[E]" not in str(app.query_one("#actions", Static).content)

    asyncio.run(_test())


def test_show_result_handles_command_with_brackets_safely(tmp_path: Path) -> None:
    """Commands containing Rich-like brackets render literally without MarkupError."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test():
            prepared = _make_prepared(command="[ -f a.txt ] && echo [ok]")
            app._show_result(prepared)
            result_text = str(app.query_one("#result", Static).content)
            assert "[SAFE]" in result_text
            assert "[ -f a.txt ] && echo [ok]" in result_text

    asyncio.run(_test())


def test_modify_screen_allows_typing_q_and_keeps_command_on_empty_edit(
    tmp_path: Path,
) -> None:
    """Typing q/y/n in ModifyScreen edits text; empty edit keeps current command."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            prepared = _make_prepared(command="cat a.json", level=SafetyLevel.SAFE)
            app._show_result(prepared)

            await pilot.press("m")
            await pilot.pause()
            assert isinstance(app.screen, ModifyScreen)

            modified_input = app.screen.query_one("#modified-command", Input)
            modified_input.value = ""
            with patch.object(app.service, "prepare_command") as mock_prepare:
                await pilot.press("j", "q", "space", "full_stop", "enter")
                await pilot.pause()

            mock_prepare.assert_not_called()
            assert app.is_running
            assert _ui_state(app) == UIState.REVIEW
            assert app._prepared is not None
            assert app._prepared.generated.command == "jq ."

            app._on_modified("   ")
            result_text = str(app.query_one("#result", Static).content)
            assert "không được để trống" in result_text.lower()
            assert "jq ." in result_text

            app._on_modified("echo ok\nrm -rf /tmp/x")
            multiline_text = str(app.query_one("#result", Static).content)
            assert "một dòng lệnh" in multiline_text.lower()
            assert app._prepared.generated.command == "jq ."

    asyncio.run(_test())


def test_describe_action_shows_vietnamese_error_when_ollama_unavailable(
    tmp_path: Path,
) -> None:
    """Ollama failure during Describe shows Vietnamese error and stays in REVIEW."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            app._show_result(_make_prepared(command="ls -la"))
            with patch.object(
                app.service,
                "explain_command",
                side_effect=RuntimeError("Ollama request timed out after 30 seconds."),
            ):
                await pilot.press("d")
                await app.workers.wait_for_complete()
                await pilot.pause()

            assert _ui_state(app) == UIState.REVIEW
            assert OLLAMA_UNAVAILABLE_MESSAGE in str(
                app.query_one("#result", Static).content
            )

    asyncio.run(_test())


# ---------------------------------------------------------------------------
# Background LLM generation, explanation, and error handling tests
# ---------------------------------------------------------------------------


def test_handle_generation_error_updates_result_area(tmp_path: Path) -> None:
    """BUG-09 / PA04 TC-04: Ollama error shows Vietnamese text and keeps prompt."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            with patch.object(
                app.service,
                "prepare_command",
                side_effect=RuntimeError("Ollama is not running"),
            ):
                app._handle_generation("trigger error")
                await app.workers.wait_for_complete()
                await pilot.pause()

            result_text = str(app.query_one("#result", Static).content)
            prompt = app.query_one("#prompt", TextArea)
            assert OLLAMA_UNAVAILABLE_MESSAGE in result_text
            assert prompt.text == "trigger error"
            assert prompt.disabled is False
            assert app.focused is prompt
            assert app._state == UIState.IDLE

    asyncio.run(_test())


def test_ollama_error_allows_retry_when_service_recovers(tmp_path: Path) -> None:
    """PA04 TC-04: after Ollama failure, user can retry with Enter and succeed."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        prepared = _make_prepared(prompt="list files", command="ls -la")
        async with app.run_test() as pilot:
            with patch.object(
                app.service,
                "prepare_command",
                side_effect=[
                    RuntimeError(
                        "Could not connect to Ollama. Check that Ollama is running."
                    ),
                    prepared,
                ],
            ) as mock_prepare:
                await pilot.press(*"list files", "enter")
                await app.workers.wait_for_complete()
                await pilot.pause()

                assert OLLAMA_UNAVAILABLE_MESSAGE in str(
                    app.query_one("#result", Static).content
                )
                assert app.query_one("#prompt", TextArea).text == "list files"

                await pilot.press("enter")
                await app.workers.wait_for_complete()
                await pilot.pause()

            assert mock_prepare.call_count == 2
            assert app._state == UIState.REVIEW
            assert app._prepared is prepared
            assert "[SAFE]" in str(app.query_one("#result", Static).content)

    asyncio.run(_test())


def test_describe_action_requests_explanation_in_background(tmp_path: Path) -> None:
    """Pressing D requests an explanation without blocking the TUI."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            app._prepared = _make_prepared(command="mkdir demo")
            with patch.object(
                app.service,
                "explain_command",
                return_value="Creates the demo directory.",
            ) as explain:
                app.action_describe_action()
                await app.workers.wait_for_complete()
                await pilot.pause()

            explain.assert_called_once_with("mkdir demo")
            result_text = str(app.query_one("#result", Static).content)
            assert "Creates the demo directory." in result_text
            assert app._prepared is not None
            assert app._prepared.generated.explanation == "Creates the demo directory."

    asyncio.run(_test())


def test_stale_generation_callback_is_ignored_after_escape(tmp_path: Path) -> None:
    """Cancelling GENERATING with Esc ignores the late worker result."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        started = threading.Event()
        release = threading.Event()
        late_prepared = _make_prepared(prompt="slow", command="echo late")

        def slow_prepare(prompt: str) -> PreparedCommand:
            started.set()
            release.wait(timeout=5)
            return late_prepared

        async with app.run_test() as pilot:
            with patch.object(app.service, "prepare_command", side_effect=slow_prepare):
                app._handle_generation("slow")
                await asyncio.to_thread(started.wait, 5)
                assert _ui_state(app) == UIState.GENERATING

                await pilot.press("escape")
                await pilot.pause()
                assert _ui_state(app) == UIState.IDLE
                assert app.query_one("#prompt", TextArea).text == "slow"

                release.set()
                await app.workers.wait_for_complete()
                await pilot.pause()

            assert _ui_state(app) == UIState.IDLE
            assert app._prepared is None
            assert "echo late" not in str(app.query_one("#result", Static).content)

    asyncio.run(_test())


def test_stale_explanation_callback_is_ignored_after_escape(tmp_path: Path) -> None:
    """Cancelling EXPLAINING with Esc returns to REVIEW and ignores late result."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        started = threading.Event()
        release = threading.Event()
        prepared = _make_prepared(command="ls -la")

        def slow_explain(command: str) -> str:
            started.set()
            release.wait(timeout=5)
            return "Late explanation"

        async with app.run_test() as pilot:
            app._show_result(prepared)
            with patch.object(app.service, "explain_command", side_effect=slow_explain):
                await pilot.press("d")
                await asyncio.to_thread(started.wait, 5)
                assert _ui_state(app) == UIState.EXPLAINING

                await pilot.press("escape")
                await pilot.pause()
                assert _ui_state(app) == UIState.REVIEW
                assert app._prepared is prepared

                release.set()
                await app.workers.wait_for_complete()
                await pilot.pause()

            assert _ui_state(app) == UIState.REVIEW
            assert app._prepared is not None
            assert app._prepared.generated.explanation == ""
            assert "Late explanation" not in str(
                app.query_one("#result", Static).content
            )

    asyncio.run(_test())


# ---------------------------------------------------------------------------
# Confirmation, keyboard Y/N/Esc, worker execution, and reset state tests
# ---------------------------------------------------------------------------


def test_on_confirmation_cancelled_updates_message() -> None:
    """When user cancels on the confirmation screen, execution is aborted."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            app._prepared = None
            app._last_prompt = ""
            app._on_confirmation(confirmed=False)

            result_text = str(app.query_one("#result", Static).content)
            assert "hủy thực thi" in result_text.lower()

    asyncio.run(_test())


def test_confirm_screen_keyboard_n_and_esc_return_to_review_without_history(
    tmp_path: Path,
) -> None:
    """Pressing N or Esc on ConfirmScreen returns to REVIEW without running/saving."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            prepared = _make_prepared(command="echo hi", level=SafetyLevel.SAFE)
            app._show_result(prepared)

            with patch("ezcli.application.execute_command") as mock_execute:
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)

                # Pressing 'e' inside ConfirmScreen must not stack another modal.
                stack_depth = len(app.screen_stack)
                await pilot.press("e")
                await pilot.pause()
                assert len(app.screen_stack) == stack_depth

                await pilot.press("n")
                await pilot.pause()
                assert not isinstance(app.screen, ConfirmScreen)
                assert app._state == UIState.REVIEW
                assert app._prepared is prepared

                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                await pilot.press("escape")
                await pilot.pause()
                assert app._state == UIState.REVIEW

                # Pressing Esc again on REVIEW aborts to IDLE without history.
                await pilot.press("escape")
                await pilot.pause()
                assert app._state == UIState.IDLE
                assert app._prepared is None

            mock_execute.assert_not_called()
            assert not (tmp_path / "history.json").exists()

    asyncio.run(_test())


def test_confirm_screen_default_focus_on_cancel_makes_enter_safe(
    tmp_path: Path,
) -> None:
    """Accidental Enter on ConfirmScreen safely cancels instead of executing."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            prepared = _make_prepared(command="echo safe", level=SafetyLevel.SAFE)
            app._show_result(prepared)

            with patch("ezcli.application.execute_command") as mock_execute:
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                await pilot.press("enter")
                await pilot.pause()

            mock_execute.assert_not_called()
            assert _ui_state(app) == UIState.REVIEW

    asyncio.run(_test())


def test_history_command_surfaces_malformed_json_error_without_crashing(
    tmp_path: Path,
) -> None:
    """Corrupt history file shows an error in HistoryScreen instead of crashing."""

    async def _test() -> None:
        bad_history = tmp_path / "bad_history.json"
        bad_history.write_text("{broken", encoding="utf-8")
        app = EZcliApp(
            service=CommandService(
                history_recorder=_recorder(tmp_path, "bad_history.json")
            ),
        )
        async with app.run_test() as pilot:
            app._handle_generation("/history")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)
            status_text = str(app.screen.query_one("#history-status", Static).content)
            assert app.is_running
            assert "Không thể đọc lịch sử" in status_text
            assert bad_history.read_text(encoding="utf-8") == "{broken"

    asyncio.run(_test())


def test_history_command_with_brackets_renders_without_markup_error(
    tmp_path: Path,
) -> None:
    """Valid history entries containing [...] render safely without Rich errors."""

    async def _test() -> None:
        recorder = _recorder(tmp_path)
        context = EnvironmentContext(
            context_id="c7b9d210-1a2b-4c3d-8e9f-001122334455",
            working_directory=str(tmp_path),
            current_shell="/bin/bash",
            os_distribution="Ubuntu 24.04",
            git_branch=None,
            captured_at=datetime.now().astimezone(),
        )
        recorder.record(
            prompt="check file [a]",
            command="[ -f a.txt ] && echo [ok]",
            explanation=None,
            context=context,
            result=ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                safety=SafetyResult(level=SafetyLevel.SAFE),
                stdout="",
                stderr="",
                exit_code=0,
                execution_duration_ms=2,
            ),
        )
        app = EZcliApp(service=CommandService(history_recorder=recorder))
        async with app.run_test() as pilot:
            app._handle_generation("/history")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)
            detail_text = str(app.screen.query_one("#history-detail", Static).content)
            assert "check file [a]" in detail_text
            assert "[ -f a.txt ] && echo [ok]" in detail_text

    asyncio.run(_test())


def test_execution_failed_displays_stderr_and_resets_state(tmp_path: Path) -> None:
    """PA02 UC01 12a: nonzero exit code shows stderr, keeps app stable, resets IDLE."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        prepared = _make_prepared(prompt="read missing", command="cat missing.txt")
        failed_result = ExecutionResult(
            status=ExecutionStatus.FAILED,
            safety=prepared.safety,
            stdout="",
            stderr="cat: missing.txt: No such file or directory\n",
            exit_code=1,
            execution_duration_ms=5,
        )

        async with app.run_test() as pilot:
            app._last_prompt = "read missing"
            app._show_result(prepared)

            with patch("ezcli.application.execute_command", return_value=failed_result):
                app._on_confirmation(confirmed=True)
                await app.workers.wait_for_complete()
                await pilot.pause()

            result_text = str(app.query_one("#result", Static).content)
            assert "Trạng thái: failed" in result_text
            assert "Mã thoát: 1" in result_text
            assert "No such file or directory" in result_text
            assert _ui_state(app) == UIState.IDLE
            assert app._prepared is None
            assert app.query_one("#prompt").disabled is False

    asyncio.run(_test())


def test_modify_safety_storage_error_restores_review_state(tmp_path: Path) -> None:
    async def _test() -> None:
        app = _isolated_app(tmp_path)
        prepared = _make_prepared(command="echo original")
        error = StorageReadError(
            StorageErrorCode.JSON_MALFORMED,
            tmp_path / "safety_rules.json",
            "invalid JSON",
        )

        async with app.run_test() as pilot:
            app._show_result(prepared)
            with patch("ezcli.application.check_command", side_effect=error):
                app._on_modified("echo modified")
                await pilot.pause()

            result_text = str(app.query_one("#result", Static).content)
            assert app._prepared == prepared
            assert app.state == UIState.REVIEW
            assert "Không thể kiểm tra an toàn" in result_text
            assert "invalid JSON" in result_text

    asyncio.run(_test())


def test_execution_safety_storage_error_restores_review_state(tmp_path: Path) -> None:
    async def _test() -> None:
        app = _isolated_app(tmp_path)
        prepared = _make_prepared(command="echo original")
        error = StorageReadError(
            StorageErrorCode.JSON_MALFORMED,
            tmp_path / "safety_rules.json",
            "invalid JSON",
        )

        async with app.run_test() as pilot:
            app._show_result(prepared)
            with patch("ezcli.application.execute_command", side_effect=error):
                app._on_confirmation(confirmed=True)
                await app.workers.wait_for_complete()
                await pilot.pause()

            result_text = str(app.query_one("#result", Static).content)
            assert app._prepared == prepared
            assert app.state == UIState.REVIEW
            assert "Không thể kiểm tra an toàn" in result_text
            assert "invalid JSON" in result_text

    asyncio.run(_test())


def test_changed_warning_requires_a_new_confirmation(tmp_path: Path) -> None:
    async def _test() -> None:
        app = _isolated_app(tmp_path)
        prepared = _make_prepared(command="echo original", level=SafetyLevel.SAFE)
        updated_safety = SafetyResult(
            level=SafetyLevel.WARNING,
            reasons=("New warning rule matched.",),
        )
        recheck_result = ExecutionResult(
            status=ExecutionStatus.CANCELLED,
            safety=updated_safety,
            stderr="Safety warnings changed; updated confirmation is required.",
        )
        success_result = ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            safety=updated_safety,
            stdout="done\n",
            exit_code=0,
        )

        async with app.run_test() as pilot:
            app._show_result(prepared)
            with (
                patch(
                    "ezcli.application.execute_command",
                    side_effect=[recheck_result, success_result],
                ) as execute,
                patch.object(app.service, "record_outcome") as record,
            ):
                await pilot.press("e")
                await pilot.pause()
                await pilot.press("y")
                await app.workers.wait_for_complete()
                await pilot.pause()

                assert isinstance(app.screen, ConfirmScreen)
                assert app._prepared is not None
                assert app._prepared.safety == updated_safety
                assert "New warning rule matched." in str(
                    app.screen.query_one(Static).content
                )
                record.assert_not_called()

                await pilot.press("y")
                await app.workers.wait_for_complete()
                await pilot.pause()

            assert execute.call_count == 2
            assert (
                execute.call_args_list[1].kwargs["confirmed_safety"] == updated_safety
            )
            record.assert_called_once()
            assert app.state == UIState.IDLE

    asyncio.run(_test())


def test_keyboard_y_executes_in_worker_locks_keys_and_resets_state(
    tmp_path: Path,
) -> None:
    """BUG-10: Y confirms, worker executes, locks actions while running, resets IDLE."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        started = threading.Event()
        release = threading.Event()
        prepared = _make_prepared(prompt="say hi", command="echo hi")
        exec_result = ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            safety=prepared.safety,
            stdout="hi\n",
            stderr="",
            exit_code=0,
            execution_duration_ms=12,
        )

        def slow_execute(*args: object, **kwargs: object) -> ExecutionResult:
            started.set()
            release.wait(timeout=5)
            return exec_result

        async with app.run_test() as pilot:
            app._last_prompt = "say hi"
            app._show_result(prepared)

            with patch(
                "ezcli.application.execute_command", side_effect=slow_execute
            ) as execute:
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)

                await pilot.press("y")
                await asyncio.to_thread(started.wait, 5)
                assert _ui_state(app) == UIState.EXECUTING

                # Keys (including repeated confirms) must be locked while running.
                await pilot.press("escape", "a", "e", "y", "y", "m", "d")
                await pilot.pause()
                assert _ui_state(app) == UIState.EXECUTING

                release.set()
                await app.workers.wait_for_complete()
                await pilot.pause()

                # State is reset to IDLE; pressing 'e' must not re-run old command.
                assert _ui_state(app) == UIState.IDLE
                assert app._prepared is None
                prompt = app.query_one("#prompt", TextArea)
                assert prompt.disabled is False
                assert prompt.text == ""
                assert app.focused is prompt

                result_text = str(app.query_one("#result", Static).content)
                assert "Trạng thái: success" in result_text
                assert "Mã thoát: 0" in result_text
                assert "hi" in result_text

                execute.assert_called_once()

    asyncio.run(_test())


def test_execution_surfaces_history_save_error_without_hiding_output(
    tmp_path: Path,
) -> None:
    """BUG-04: history write failure displays warning alongside command output."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        prepared = _make_prepared(command="echo ok")
        exec_result = ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            safety=prepared.safety,
            stdout="ok\n",
            stderr="",
            exit_code=0,
        )

        async with app.run_test() as pilot:
            app._last_prompt = "say ok"
            app._show_result(prepared)

            with (
                patch("ezcli.application.execute_command", return_value=exec_result),
                patch.object(
                    app.service, "record_outcome", side_effect=OSError("disk full")
                ),
            ):
                app._on_confirmation(confirmed=True)
                await app.workers.wait_for_complete()
                await pilot.pause()

            result_text = str(app.query_one("#result", Static).content)
            assert "Trạng thái: success" in result_text
            assert "ok" in result_text
            assert "Không thể lưu lịch sử" in result_text
            assert "disk full" in result_text
            assert app._state == UIState.IDLE

    asyncio.run(_test())


def test_on_confirmation_output_has_no_stdout_stderr_prefixes(tmp_path: Path) -> None:
    """When a command is executed, output does not have STDOUT/STDERR labels."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test() as pilot:
            app._prepared = _make_prepared(command="echo hello", level=SafetyLevel.SAFE)
            app._last_prompt = "say hello"
            mock_result = ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                safety=SafetyResult(level=SafetyLevel.SAFE),
                stdout="hello\n",
                stderr="",
                exit_code=0,
            )

            with patch("ezcli.application.execute_command", return_value=mock_result):
                app._on_confirmation(confirmed=True)
                await app.workers.wait_for_complete()
                await pilot.pause()

            result_text = str(app.query_one("#result", Static).content)
            assert "STDOUT:" not in result_text
            assert "STDERR:" not in result_text
            assert "Trạng thái: success" in result_text
            assert "hello" in result_text
            assert app._prepared is None

    asyncio.run(_test())


# ---------------------------------------------------------------------------
# ConfirmScreen modal tests
# ---------------------------------------------------------------------------


def test_confirm_screen_dismiss_true_on_confirm() -> None:
    """ConfirmScreen dismisses with True when user clicks confirm."""

    async def _test() -> None:
        prepared = _make_prepared(command="echo test", level=SafetyLevel.SAFE)
        screen = ConfirmScreen(prepared)
        screen.dismiss = MagicMock()  # type: ignore[method-assign]

        event = MagicMock()
        event.button.id = "confirm"
        screen.on_button_pressed(event)

        screen.dismiss.assert_called_once_with(True)

    asyncio.run(_test())


def test_confirm_screen_dismiss_false_on_back() -> None:
    """ConfirmScreen dismisses with False when user clicks back."""

    async def _test() -> None:
        prepared = _make_prepared(command="echo test", level=SafetyLevel.SAFE)
        screen = ConfirmScreen(prepared)
        screen.dismiss = MagicMock()  # type: ignore[method-assign]

        event = MagicMock()
        event.button.id = "back"
        screen.on_button_pressed(event)

        screen.dismiss.assert_called_once_with(False)

    asyncio.run(_test())


def test_confirm_screen_warning_shows_reasons_and_executes_on_y(tmp_path: Path) -> None:
    """WARNING confirmation modal lists reasons and executes when Y is pressed."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        prepared = _make_prepared(
            command="sudo apt update",
            level=SafetyLevel.WARNING,
            reasons=("Elevated privileges required.",),
        )
        exec_result = ExecutionResult(
            status=ExecutionStatus.SUCCESS,
            safety=prepared.safety,
            stdout="updated\n",
            stderr="",
            exit_code=0,
        )

        async with app.run_test() as pilot:
            app._show_result(prepared)
            with patch(
                "ezcli.application.execute_command", return_value=exec_result
            ) as run:
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                modal_text = str(app.screen.query_one(Static).content)
                assert "CẢNH BÁO" in modal_text
                assert "Elevated privileges required." in modal_text

                await pilot.press("y")
                await app.workers.wait_for_complete()
                await pilot.pause()

            run.assert_called_once()
            assert "updated" in str(app.query_one("#result", Static).content)

    asyncio.run(_test())


# ---------------------------------------------------------------------------
# /plugin slash command TUI tests
# ---------------------------------------------------------------------------


def test_tui_plugin_list_displays_plugin_catalog() -> None:
    """Submitting /plugin displays plugin catalog and keeps prompt enabled."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            app._handle_generation("/plugin")
            result_text = str(app.query_one("#result", Static).content)

            assert "QUẢN LÝ PLUGINS" in result_text
            assert "tldr" in result_text
            assert app.query_one("#prompt").disabled is False
            assert app._prepared is None

    asyncio.run(_test())


def test_tui_plugin_install_prepares_command_when_not_installed() -> None:
    """Submitting /plugin install <name> prepares command and disables prompt."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            with patch("ezcli.plugins.shutil.which", return_value=None):
                app._handle_generation("/plugin install tldr")

            result_text = str(app.query_one("#result", Static).content)
            assert "Chuẩn bị cài đặt" in result_text
            assert "Thư mục hiện tại:" in result_text
            assert app._prepared is not None
            assert app._prepared.generated.command == "pip install tldr"
            assert app._prepared.context is not None
            assert app._prepared.context.working_directory == str(Path.cwd())
            assert app.query_one("#prompt").disabled is True

    asyncio.run(_test())


def test_tui_plugin_install_notifies_when_already_installed() -> None:
    """Submitting /plugin install <name> notifies user when already installed."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test():
            with patch("ezcli.plugins.shutil.which", return_value="/usr/bin/tldr"):
                app._handle_generation("/plugin install tldr")

            result_text = str(app.query_one("#result", Static).content)
            assert "đã được cài đặt" in result_text
            assert app._prepared is None
            assert app.query_one("#prompt").disabled is False

    asyncio.run(_test())


def test_tui_plugin_remove_blocked_command_renders_label_and_locks_actions(
    tmp_path: Path,
) -> None:
    """Blocked plugin uninstall command renders [BLOCKED], reason, and locks E/M."""

    async def _test() -> None:
        app = _isolated_app(tmp_path)
        async with app.run_test():
            with patch("ezcli.plugins.shutil.which", return_value="/usr/bin/fzf"):
                app._handle_generation("/plugin remove fzf")

            result_text = str(app.query_one("#result", Static).content)
            actions_text = str(app.query_one("#actions", Static).content)
            assert "[BLOCKED]" in result_text
            assert "Lý do bị chặn:" in result_text
            assert "[E]" not in actions_text
            assert "[M]" not in actions_text

    asyncio.run(_test())


# ---------------------------------------------------------------------------
# Slash command autocomplete menu tests (PA02 §5.2)
# ---------------------------------------------------------------------------


def test_enter_submits_typed_command_not_menu() -> None:
    """Enter on a typed `/plugin list` submits it instead of picking a suggestion."""

    async def _test() -> None:
        app = EZcliApp()
        sent: list[str] = []
        with patch.object(app, "_handle_generation", side_effect=sent.append):
            async with app.run_test() as pilot:
                await pilot.press("slash", *"plugin", "space", *"list")
                await pilot.pause()
                await pilot.press("enter")
                await pilot.pause()
                assert sent == ["/plugin list"]

    asyncio.run(_test())


def test_down_enter_fills_without_submit() -> None:
    """Down + Enter fills the highlighted command, keeps cursor at the end."""

    async def _test() -> None:
        app = EZcliApp()
        sent: list[str] = []
        first = next(iter(SLASH_COMMANDS))
        with patch.object(app, "_handle_generation", side_effect=sent.append):
            async with app.run_test() as pilot:
                await pilot.press("slash")
                await pilot.pause()
                await pilot.press("down", "enter")
                await pilot.pause()
                prompt = app.query_one("#prompt", TextArea)
                assert prompt.text == first
                assert sent == []
                assert prompt.cursor_location == prompt.document.end

                await pilot.press("space", "l")
                await pilot.pause()
                assert prompt.text == f"{first} l"

    asyncio.run(_test())


def test_escape_closes_menu_from_prompt() -> None:
    """Escape hides the menu while the prompt keeps focus."""

    async def _test() -> None:
        app = EZcliApp()
        async with app.run_test() as pilot:
            await pilot.press("slash")
            await pilot.pause()
            assert app.query_one("#command-list").display is True
            await pilot.press("escape")
            await pilot.pause()
            assert app.query_one("#command-list").display is False
            assert app.focused is app.query_one("#prompt")

    asyncio.run(_test())
