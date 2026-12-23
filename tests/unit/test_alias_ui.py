"""Offline unit tests for UC03 AliasScreen, CRUD modals, and EZcliApp integration."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

from textual import events
from textual.containers import VerticalScroll
from textual.widget import Widget
from textual.widgets import Button, Input, OptionList, Static, TextArea

from ezcli.application import CommandService, PreparedCommand
from ezcli.domain.models import (
    ExecutionResult,
    ExecutionStatus,
    GeneratedCommand,
    SafetyLevel,
    SafetyResult,
)
from ezcli.llm import LLMResult
from ezcli.safety import AliasService, AliasStore
from ezcli.storage import (
    HistoryRecorder,
    JsonStore,
    StorageErrorCode,
    StorageReadError,
    StorageWriteError,
    create_history_recorder,
)
from ezcli.tui import (
    ALIAS_CREATED_MESSAGE,
    ALIAS_DELETED_MESSAGE,
    ALIAS_UPDATED_MESSAGE,
    CHANGED_ALIAS_MESSAGE,
    DELETE_STALE_ALIAS_MESSAGE,
    EMPTY_ALIASES_MESSAGE,
    MALFORMED_ALIASES_MESSAGE,
    MISSING_ALIAS_MESSAGE,
    MULTILINE_COMMAND_ERROR_MESSAGE,
    MULTILINE_NAME_ERROR_MESSAGE,
    OVERWRITE_CONFIRM_MESSAGE,
    AliasConfirmScreen,
    AliasFormScreen,
    AliasScreen,
    ConfirmScreen,
    EZcliApp,
    HistoryScreen,
    ModifyScreen,
    UIState,
)
from ezcli.tui.commands import SLASH_COMMANDS


class _FakeLLM:
    """Offline LLM double; verifies alias reload does not call Ollama."""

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


def _make_recorder(tmp_path: Path) -> HistoryRecorder:
    return create_history_recorder(
        JsonStore(),
        config_path=tmp_path / "config.json",
        history_path=tmp_path / "history.json",
    )


def _make_alias_service(tmp_path: Path) -> AliasService:
    store = AliasStore(
        path=tmp_path / "aliases.json",
        history_path=tmp_path / "history.json",
    )
    return AliasService(store=store)


def _make_app(
    tmp_path: Path,
    *,
    llm: _FakeLLM | None = None,
    alias_service: AliasService | None = None,
) -> EZcliApp:
    return EZcliApp(
        service=CommandService(
            llm_client=llm or _FakeLLM(),
            history_recorder=_make_recorder(tmp_path),
        ),
        alias_service=alias_service or _make_alias_service(tmp_path),
    )


def _ui_state(app: EZcliApp) -> UIState:
    return app.state


def _focused(app: EZcliApp) -> Widget | None:
    return app.screen.focused


async def _wait_event(event: threading.Event, timeout: float = 2.0) -> bool:
    """Wait for a threading.Event without borrowing a ThreadPoolExecutor thread."""
    deadline = time.monotonic() + timeout
    while not event.is_set():
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(0.01)
    return True


def test_empty_aliases_via_slash_and_f3_preserves_draft_and_ctrl_q(
    tmp_path: Path,
) -> None:
    """Opening /alias and F3 shows empty hint, preserves draft on Esc, allows Ctrl+Q."""
    assert "/alias" in SLASH_COMMANDS

    async def _test() -> None:
        app = _make_app(tmp_path)

        async with app.run_test() as pilot:
            # Open via /alias clears prompt and displays empty list message.
            app._handle_generation("/alias")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            assert app.query_one("#prompt", TextArea).text == ""
            status = app.screen.query_one("#alias-status", Static)
            assert status.display is True
            assert EMPTY_ALIASES_MESSAGE in str(status.content)
            assert app.screen.query_one("#alias-list", OptionList).display is False

            # Pressing E/D/Enter on an empty list is a safe no-op.
            await pilot.press("e", "d", "enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)

            # Esc closes AliasScreen and restores focus to #prompt.
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, AliasScreen)
            assert _ui_state(app) == UIState.IDLE
            assert app.focused is app.query_one("#prompt")

            # F3 from IDLE preserves unsent draft text on Esc.
            await pilot.press(*"draft text")
            await pilot.press("f3")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)

            # Pressing F3 again does not stack another AliasScreen.
            stack_depth = len(app.screen_stack)
            await pilot.press("f3")
            await pilot.pause()
            assert len(app.screen_stack) == stack_depth

            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, AliasScreen)
            assert app.query_one("#prompt", TextArea).text == "draft text"

            # Ctrl+Q quits cleanly from inside AliasScreen.
            await pilot.press("f3", "ctrl+q")
            await pilot.pause()
            assert app.return_code is not None or not app.is_running

    asyncio.run(_test())


def test_slash_menu_selects_alias_and_cross_modal_f2_f3_are_locked(
    tmp_path: Path,
) -> None:
    """Slash menu `/` opens /alias by keyboard; F2/F3 do not stack across modals."""

    async def _test() -> None:
        app = _make_app(tmp_path)

        async with app.run_test(size=(80, 24)) as pilot:
            # Select `/alias` through the `/` slash-command suggestion menu.
            await pilot.press("/")
            await pilot.pause()
            assert app.query_one("#command-list").display is True
            alias_idx = list(SLASH_COMMANDS).index("/alias")
            await pilot.press("enter")
            for _ in range(alias_idx):
                await pilot.press("down")
            await pilot.press("enter")
            await pilot.pause()
            assert app.query_one("#prompt", TextArea).text == "/alias"

            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)

            # F2 inside AliasScreen must not open HistoryScreen on top.
            await pilot.press("f2")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)

            # Form modal at standard 80x24 keeps action buttons visible inside screen.
            await pilot.press("n")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            save_btn = app.screen.query_one("#alias-save", Button)
            cancel_btn = app.screen.query_one("#alias-cancel", Button)
            assert save_btn.region.bottom <= app.screen.size.height
            assert cancel_btn.region.bottom <= app.screen.size.height

            await pilot.press("escape", "escape")
            await pilot.pause()
            assert not isinstance(app.screen, AliasScreen)

            # F3 inside HistoryScreen must not open AliasScreen on top.
            await pilot.press("f2")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)
            await pilot.press("f3")
            await pilot.pause()
            assert isinstance(app.screen, HistoryScreen)

    asyncio.run(_test())


def test_create_alias_and_duplicate_overwrite_cancel_and_confirm(
    tmp_path: Path,
) -> None:
    """PA04 TC-07 & PA02 UC03 5a: create findpy, persist, cancel/confirm overwrite."""

    async def _test() -> None:
        alias_service = _make_alias_service(tmp_path)
        aliases_file = tmp_path / "aliases.json"
        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test() as pilot:
            await pilot.press("f3", "n")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            assert _focused(app) is app.screen.query_one("#alias-name")

            # Type letters that overlap AliasScreen shortcuts (n/e/d/y/q) to confirm
            # form inputs never hijack character typing.
            await pilot.press(*"findpy")
            await pilot.press("tab")
            await pilot.press(*'find . -name "*.py" -type f')
            await pilot.press("tab")
            await pilot.press(*"Tim tep Python")
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            status = app.screen.query_one("#alias-status", Static)
            assert status.display is True
            assert ALIAS_CREATED_MESSAGE in str(status.content)

            option_list = app.screen.query_one("#alias-list", OptionList)
            assert option_list.display is True
            assert option_list.option_count == 1
            assert _focused(app) is option_list
            detail_text = str(app.screen.query_one("#alias-detail", Static).content)
            assert "findpy" in detail_text
            assert 'find . -name "*.py" -type f' in detail_text
            assert "Tim tep Python" in detail_text

            # Verify JSON persisted to disk.
            saved_rows = json.loads(aliases_file.read_text(encoding="utf-8"))
            assert len(saved_rows) == 1
            original_id = saved_rows[0]["alias_id"]
            assert saved_rows[0]["alias_name"] == "findpy"
            assert saved_rows[0]["command"] == 'find . -name "*.py" -type f'
            assert saved_rows[0]["description"] == "Tim tep Python"

            # Attempt duplicate alias creation -> prompts overwrite confirmation.
            await pilot.press("n")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            await pilot.press(*"findpy")
            await pilot.press("tab")
            await pilot.press(*'find . -name "*.md" -type f')
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, AliasConfirmScreen)
            msg = str(app.screen.query_one("#alias-confirm-message", Static).content)
            assert OVERWRITE_CONFIRM_MESSAGE in msg

            # Cancel overwrite with N: file unchanged, form kept, focus on #alias-name.
            await pilot.press("n")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            assert _focused(app) is app.screen.query_one("#alias-name")
            assert app.screen.query_one("#alias-name", Input).value == "findpy"
            assert (
                app.screen.query_one("#alias-command", Input).value
                == 'find . -name "*.md" -type f'
            )
            disk_after_cancel = json.loads(aliases_file.read_text(encoding="utf-8"))
            assert disk_after_cancel[0]["command"] == 'find . -name "*.py" -type f'

            # Submit again and confirm overwrite with Y: updates keeping alias_id.
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            await pilot.press("y")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            assert ALIAS_CREATED_MESSAGE in str(
                app.screen.query_one("#alias-status", Static).content
            )
            disk_after_overwrite = json.loads(aliases_file.read_text(encoding="utf-8"))
            assert len(disk_after_overwrite) == 1
            assert disk_after_overwrite[0]["alias_id"] == original_id
            assert disk_after_overwrite[0]["command"] == 'find . -name "*.md" -type f'
            assert disk_after_overwrite[0]["description"] is None

    asyncio.run(_test())


def test_stale_overwrite_confirmation_blocks_overwrite_and_preserves_form(
    tmp_path: Path,
) -> None:
    """When target changes while confirm modal is open, stale error prevents write."""

    async def _test() -> None:
        alias_service = _make_alias_service(tmp_path)
        existing = alias_service.create_alias("dup", "echo v1", description="old")
        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test() as pilot:
            await pilot.press("f3", "n")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)

            await pilot.press(*"dup")
            await pilot.press("tab")
            await pilot.press(*"echo my-new")
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)

            # Another process modifies the existing alias before the user presses Y.
            alias_service.update_alias(existing.alias_id, command="echo v2-external")

            await pilot.press("y")
            await pilot.pause()

            # Stale confirmation must NOT overwrite; form stays open with current info.
            assert isinstance(app.screen, AliasFormScreen)
            err_widget = app.screen.query_one("#alias-form-error", Static)
            assert err_widget.display is True
            assert "đã thay đổi" in str(err_widget.content)
            assert "echo v2-external" in str(err_widget.content)
            assert app.screen.query_one("#alias-name", Input).value == "dup"
            assert app.screen.query_one("#alias-command", Input).value == "echo my-new"

            current_on_disk = alias_service.get_alias("dup")
            assert current_on_disk is not None
            assert current_on_disk.command == "echo v2-external"

            # Submitting again fetches a fresh snapshot and confirms cleanly.
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            detail = str(app.screen.query_one("#alias-confirm-detail", Static).content)
            assert "echo v2-external" in detail
            await pilot.press("y")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            updated = alias_service.get_alias("dup")
            assert updated is not None
            assert updated.command == "echo my-new"

    asyncio.run(_test())


def test_edit_rename_overwrite_and_delete_alias_keyboard_flow(
    tmp_path: Path,
) -> None:
    """Edit (including clearing description & rename overwrite) and Delete (N/Y)."""

    async def _test() -> None:
        alias_service = _make_alias_service(tmp_path)
        alias_service.create_alias("alpha", "echo alpha", description="mo ta cu")
        alias_service.create_alias("beta", "echo beta", description="mo ta beta")
        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test() as pilot:
            await pilot.press("f3")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)

            # Highlighting row 1 ("beta"), opening N then Esc keeps highlight on row 1.
            option_list = app.screen.query_one("#alias-list", OptionList)
            await pilot.press("down")
            await pilot.pause()
            assert option_list.highlighted == 1
            await pilot.press("n", "escape")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)
            assert option_list.highlighted == 1
            await pilot.press("up")
            await pilot.pause()
            assert option_list.highlighted == 0

            # Edit first alias ("alpha"): update command and clear description to None.
            await pilot.press("e")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            cmd_input = app.screen.query_one("#alias-command", Input)
            desc_input = app.screen.query_one("#alias-description", Input)
            cmd_input.value = "echo alpha-v2"
            desc_input.value = "   "
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            assert ALIAS_UPDATED_MESSAGE in str(
                app.screen.query_one("#alias-status", Static).content
            )
            alpha = alias_service.get_alias("alpha")
            assert alpha is not None
            assert alpha.command == "echo alpha-v2"
            assert alpha.description is None

            # Rename "alpha" to existing "beta" -> asks overwrite confirmation.
            await pilot.press("e")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            app.screen.query_one("#alias-name", Input).value = "beta"
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, AliasConfirmScreen)
            assert OVERWRITE_CONFIRM_MESSAGE in str(
                app.screen.query_one("#alias-confirm-message", Static).content
            )
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            assert len(alias_service.list_aliases()) == 2

            # Confirm rename overwrite with Y -> merges into one alias named "beta".
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            await pilot.press("y")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            remaining = alias_service.list_aliases()
            assert len(remaining) == 1
            assert remaining[0].alias_name == "beta"
            assert remaining[0].command == "echo alpha-v2"

            # Delete alias: cancel with N keeps it; confirm with Y removes it.
            await pilot.press("d")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            await pilot.press("n")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)
            assert len(alias_service.list_aliases()) == 1

            await pilot.press("d")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            await pilot.press("y")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            assert alias_service.list_aliases() == []
            status_text = str(app.screen.query_one("#alias-status", Static).content)
            assert ALIAS_DELETED_MESSAGE in status_text
            assert EMPTY_ALIASES_MESSAGE in status_text

    asyncio.run(_test())


def test_validation_errors_and_io_write_error_keep_form_inputs(
    tmp_path: Path,
) -> None:
    """BR-05, Bash syntax check, and UC03 6a I/O error keep typed form data intact."""

    async def _test() -> None:
        alias_service = _make_alias_service(tmp_path)
        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test() as pilot:
            await pilot.press("f3", "n")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)

            # 1. Invalid name with space -> stays in form, focuses #alias-name.
            app.screen.query_one("#alias-name", Input).value = "bad name"
            app.screen.query_one("#alias-command", Input).value = "echo ok"
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, AliasFormScreen)
            err = app.screen.query_one("#alias-form-error", Static)
            assert err.display is True
            assert _focused(app) is app.screen.query_one("#alias-name")
            assert app.screen.query_one("#alias-name", Input).value == "bad name"
            assert app.screen.query_one("#alias-command", Input).value == "echo ok"

            # 2. Reserved Linux command name ("ls").
            app.screen.query_one("#alias-name", Input).value = "ls"
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            assert "lệnh hệ thống" in str(err.content)
            assert _focused(app) is app.screen.query_one("#alias-name")

            # 3. Invalid Bash syntax via real `bash -n -c` -> focuses #alias-command.
            app.screen.query_one("#alias-name", Input).value = "broken_syntax"
            app.screen.query_one("#alias-command", Input).value = "if true; then"
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            assert "Cú pháp câu lệnh Bash không hợp lệ" in str(err.content)
            assert _focused(app) is app.screen.query_one("#alias-command")
            assert (
                app.screen.query_one("#alias-command", Input).value == "if true; then"
            )

            # 4. UC03 6a: StorageWriteError (PERMISSION_DENIED) preserves form draft.
            app.screen.query_one("#alias-name", Input).value = "myalias"
            app.screen.query_one("#alias-command", Input).value = "echo saved"
            app.screen.query_one("#alias-description", Input).value = "giu lai draft"
            write_err = StorageWriteError(
                StorageErrorCode.PERMISSION_DENIED,
                tmp_path / "aliases.json",
                "permission denied",
            )
            with patch.object(alias_service, "create_alias", side_effect=write_err):
                await pilot.press("enter")
                await pilot.pause()

            assert isinstance(app.screen, AliasFormScreen)
            assert app.is_running
            assert "Không có quyền lưu tệp aliases.json" in str(err.content)
            assert app.screen.query_one("#alias-name", Input).value == "myalias"
            assert app.screen.query_one("#alias-command", Input).value == "echo saved"
            assert (
                app.screen.query_one("#alias-description", Input).value
                == "giu lai draft"
            )

            # Escape closes form cleanly without crashing.
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)

    asyncio.run(_test())


def test_malformed_aliases_json_reports_error_preserves_file_and_recovers(
    tmp_path: Path,
) -> None:
    """PA04 TC-09: corrupt aliases.json reports error, keeps file, Esc recovers."""
    malformed = (
        '[{"alias_id": "2c4e6a80-1b3d-4f5a-9c7e-2468ace01357", '
        '"alias_name": "find-big-logs", '
        '"command": "find /var/log -type f -name \'*.log\' -size +50M", '
        '"description": "Tìm tệp log lớn", '
        '"source_history_id": null, '
        '"created_at": "2026-12-01T14:22:00+07:00", '
        '"updated_at": "2026-12-01T14:22:00+07:00"'
    )

    async def _test() -> None:
        aliases_file = tmp_path / "aliases.json"
        aliases_file.write_text(malformed, encoding="utf-8")
        app = _make_app(tmp_path)

        async with app.run_test() as pilot:
            await pilot.press("f3")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            status = app.screen.query_one("#alias-status", Static)
            assert status.display is True
            assert MALFORMED_ALIASES_MESSAGE in str(status.content)
            assert aliases_file.read_text(encoding="utf-8") == malformed

            # Pressing N while corrupt keeps showing error and never touches the file.
            await pilot.press("n")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)
            assert aliases_file.read_text(encoding="utf-8") == malformed

            # Esc closes AliasScreen cleanly; main screen remains usable.
            await pilot.press("escape")
            await pilot.pause()
            assert not isinstance(app.screen, AliasScreen)
            assert app.is_running
            assert _ui_state(app) == UIState.IDLE
            await pilot.press(*"pwd")
            await pilot.pause()
            assert app.query_one("#prompt", TextArea).text == "pwd"
            assert aliases_file.read_text(encoding="utf-8") == malformed

    asyncio.run(_test())


def test_reload_alias_safe_and_blocked_enforce_safety_and_confirmation(
    tmp_path: Path,
) -> None:
    """Reloading an alias skips Ollama, uses alias:<name>, enforces safety & confirm."""

    async def _test() -> None:
        llm = _FakeLLM()
        alias_service = _make_alias_service(tmp_path)
        alias_service.create_alias("safe_ls", "ls -la", description="Liet ke tep")
        alias_service.create_alias("warn_sudo", "sudo ls -la")
        alias_service.create_alias("danger_rm", "rm -rf /tmp/fake")
        app = _make_app(tmp_path, llm=llm, alias_service=alias_service)

        async with app.run_test() as pilot:
            # Reload safe alias -> enters REVIEW without calling LLM, needs Confirm.
            await pilot.press("f3", "enter")
            await pilot.pause()

            assert not isinstance(app.screen, AliasScreen)
            assert llm.generate_calls == 0
            assert _ui_state(app) == UIState.REVIEW
            assert app.query_one("#prompt", TextArea).text == "alias:safe_ls"
            result_text = str(app.query_one("#result", Static).content)
            assert "ls -la" in result_text
            assert "[SAFE]" in result_text

            # Pressing E opens ConfirmScreen; pressing N returns to REVIEW safely.
            await pilot.press("e")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)
            await pilot.press("n")
            await pilot.pause()
            assert _ui_state(app) == UIState.REVIEW

            # Open F3 from REVIEW and press Esc -> preserves existing REVIEW state.
            await pilot.press("f3", "escape")
            await pilot.pause()
            assert not isinstance(app.screen, AliasScreen)
            assert _ui_state(app) == UIState.REVIEW
            assert "ls -la" in str(app.query_one("#result", Static).content)

            # Reload WARNING alias -> shows [WARNING], warns in ConfirmScreen, N backs.
            await pilot.press("f3", "down", "enter")
            await pilot.pause()
            assert not isinstance(app.screen, AliasScreen)
            assert llm.generate_calls == 0
            assert _ui_state(app) == UIState.REVIEW
            assert app.query_one("#prompt", TextArea).text == "alias:warn_sudo"
            warn_result = str(app.query_one("#result", Static).content)
            assert "[WARNING]" in warn_result
            assert "sudo" in warn_result

            await pilot.press("e")
            await pilot.pause()
            assert isinstance(app.screen, ConfirmScreen)
            confirm_text = str(app.screen.query_one(Static).content)
            assert "CẢNH BÁO" in confirm_text
            await pilot.press("n")
            await pilot.pause()
            assert _ui_state(app) == UIState.REVIEW

            # Reload dangerous alias -> re-checked as BLOCKED, locks E and M.
            await pilot.press("f3", "down", "down", "enter")
            await pilot.pause()

            assert not isinstance(app.screen, AliasScreen)
            assert llm.generate_calls == 0
            assert _ui_state(app) == UIState.REVIEW
            assert app.query_one("#prompt", TextArea).text == "alias:danger_rm"
            assert "[BLOCKED]" in str(app.query_one("#result", Static).content)

            await pilot.press("e")
            await pilot.pause()
            assert not isinstance(app.screen, ConfirmScreen)
            assert "Lệnh bị chặn" in str(app.query_one("#result", Static).content)

            await pilot.press("m")
            await pilot.pause()
            assert not isinstance(app.screen, ModifyScreen)

    asyncio.run(_test())


def test_missing_or_changed_alias_does_not_reload_from_stale_cache(
    tmp_path: Path,
) -> None:
    """External delete or edit while AliasScreen is open refreshes instead of stale."""

    async def _test() -> None:
        alias_service = _make_alias_service(tmp_path)
        first = alias_service.create_alias("one", "echo one")
        second = alias_service.create_alias("two", "echo two")
        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test() as pilot:
            await pilot.press("f3")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)

            # Case 1: externally delete highlighted alias ("one") then press Enter.
            alias_service.delete_alias(first.alias_id)
            with patch.object(
                app.service,
                "prepare_existing_command",
                wraps=app.service.prepare_existing_command,
            ) as spy_prepare:
                await pilot.press("enter")
                await pilot.pause()

            assert spy_prepare.call_count == 0
            assert isinstance(app.screen, AliasScreen)
            assert _ui_state(app) == UIState.IDLE
            status = app.screen.query_one("#alias-status", Static)
            assert status.display is True
            assert MISSING_ALIAS_MESSAGE in str(status.content)
            option_list = app.screen.query_one("#alias-list", OptionList)
            assert option_list.option_count == 1

            # Case 2: externally modify "two"'s command, then press Enter.
            alias_service.update_alias(second.alias_id, command="echo two-changed")
            with patch.object(
                app.service,
                "prepare_existing_command",
                wraps=app.service.prepare_existing_command,
            ) as spy_prepare2:
                await pilot.press("enter")
                await pilot.pause()

            assert spy_prepare2.call_count == 0
            assert isinstance(app.screen, AliasScreen)
            assert CHANGED_ALIAS_MESSAGE in str(status.content)
            assert "echo two-changed" in str(
                app.screen.query_one("#alias-detail", Static).content
            )

            # Pressing Enter again now reloads the reviewed updated command.
            await pilot.press("enter")
            await pilot.pause()
            assert not isinstance(app.screen, AliasScreen)
            assert _ui_state(app) == UIState.REVIEW
            assert "echo two-changed" in str(app.query_one("#result", Static).content)

            # Case 3: external delete while delete confirmation modal is open handles
            # AliasNotFoundError cleanly without crashing, and E after deletion also
            # refreshes instead of opening a stale edit form.
            third = alias_service.create_alias("three", "echo three")
            await pilot.press("f3")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)

            # Open delete confirm for "two", delete it externally, then press Y.
            await pilot.press("d")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            alias_service.delete_alias(second.alias_id)
            await pilot.press("y")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)
            assert MISSING_ALIAS_MESSAGE in str(
                app.screen.query_one("#alias-status", Static).content
            )
            assert app.screen.query_one("#alias-list", OptionList).option_count == 1

            # External delete of remaining "three" before pressing E refreshes cleanly.
            alias_service.delete_alias(third.alias_id)
            await pilot.press("e")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)
            assert MISSING_ALIAS_MESSAGE in str(
                app.screen.query_one("#alias-status", Static).content
            )
            assert app.screen.query_one("#alias-list", OptionList).display is False

    asyncio.run(_test())


def test_alias_page_down_up_brackets_and_safety_error(
    tmp_path: Path,
) -> None:
    """PgUp/PgDn scrolls detail without moving selection; brackets & safety errors."""

    async def _test() -> None:
        store = AliasStore(
            path=tmp_path / "aliases.json",
            history_path=tmp_path / "history.json",
            is_system_command=lambda _name: False,
        )
        alias_service = AliasService(store=store, syntax_checker=lambda _cmd: None)
        long_desc = "\n".join(f"dong mo ta {i}" for i in range(1, 90))
        for i in range(10):
            alias_service.create_alias(
                f"item_{i}",
                f"[ -f a_{i}.txt ] && echo [ok_{i}]",
                description=long_desc,
            )

        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test(size=(100, 40)) as pilot:
            await pilot.press("f3")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)

            option_list = app.screen.query_one("#alias-list", OptionList)
            detail_scroll = app.screen.query_one("#alias-detail-scroll", VerticalScroll)
            assert _focused(app) is option_list
            assert option_list.highlighted == 0
            assert detail_scroll.max_scroll_y > 0
            assert detail_scroll.scroll_y == 0

            # Brackets render safely without Rich MarkupError.
            detail_text = str(app.screen.query_one("#alias-detail", Static).content)
            assert "[ -f a_0.txt ] && echo [ok_0]" in detail_text

            # PageDown / PageUp scrolls detail without shifting OptionList highlight.
            await pilot.press("pagedown")
            await pilot.pause()
            assert option_list.highlighted == 0
            scrolled_y = detail_scroll.scroll_y
            assert scrolled_y > 0

            await pilot.press("pageup")
            await pilot.pause()
            assert option_list.highlighted == 0
            assert detail_scroll.scroll_y < scrolled_y

            # Safety StorageError while reloading alias does not crash and keeps IDLE.
            err = StorageReadError(
                StorageErrorCode.JSON_MALFORMED,
                tmp_path / "safety_rules.json",
                "bad json",
            )
            with patch.object(app.service, "prepare_existing_command", side_effect=err):
                await pilot.press("enter")
                await pilot.pause()

            assert not isinstance(app.screen, AliasScreen)
            assert app.is_running
            assert _ui_state(app) == UIState.IDLE
            assert app.focused is app.query_one("#prompt")
            assert "Không thể kiểm tra an toàn" in str(
                app.query_one("#result", Static).content
            )

    asyncio.run(_test())


def test_f3_is_locked_while_background_workers_or_confirm_modal_are_active(
    tmp_path: Path,
) -> None:
    """ui_contract.md §1: F3 is locked in GENERATING, EXPLAINING, EXECUTING, modals."""

    async def _test() -> None:
        app = _make_app(tmp_path)
        gen_started = threading.Event()
        gen_release = threading.Event()
        exp_started = threading.Event()
        exp_release = threading.Event()
        exe_started = threading.Event()
        exe_release = threading.Event()

        def slow_prepare(prompt: str) -> PreparedCommand:
            gen_started.set()
            gen_release.wait(timeout=5)
            return PreparedCommand(
                generated=GeneratedCommand(prompt=prompt, command="echo done"),
                safety=SafetyResult(level=SafetyLevel.SAFE),
            )

        def slow_explain(command: str) -> str:
            _ = command
            exp_started.set()
            exp_release.wait(timeout=5)
            return "Giai thich"

        def slow_execute(
            prepared: PreparedCommand,
            *,
            confirmed: bool = False,
        ) -> ExecutionResult:
            _ = prepared, confirmed
            exe_started.set()
            exe_release.wait(timeout=5)
            return ExecutionResult(
                status=ExecutionStatus.SUCCESS,
                safety=SafetyResult(level=SafetyLevel.SAFE),
                stdout="done\n",
                exit_code=0,
            )

        try:
            async with app.run_test() as pilot:
                with patch.object(
                    app.service, "prepare_command", side_effect=slow_prepare
                ):
                    app._handle_generation("tao lenh")
                    assert await _wait_event(gen_started)
                    await pilot.pause()
                    assert _ui_state(app) == UIState.GENERATING
                    await pilot.press("f3")
                    await pilot.pause()
                    assert not isinstance(app.screen, AliasScreen)
                    gen_release.set()
                    await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                    await pilot.pause()

                assert _ui_state(app) == UIState.REVIEW

                with patch.object(
                    app.service, "explain_command", side_effect=slow_explain
                ):
                    await pilot.press("d")
                    assert await _wait_event(exp_started)
                    await pilot.pause()
                    assert _ui_state(app) == UIState.EXPLAINING
                    await pilot.press("f3")
                    await pilot.pause()
                    assert not isinstance(app.screen, AliasScreen)
                    exp_release.set()
                    await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                    await pilot.pause()

                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)
                await pilot.press("f3")
                await pilot.pause()
                assert isinstance(app.screen, ConfirmScreen)

                with patch.object(
                    app.service,
                    "execute_prepared",
                    side_effect=lambda prepared, *, confirmed=False: type(
                        "_Outcome",
                        (),
                        {
                            "result": slow_execute(prepared, confirmed=confirmed),
                            "history_error": None,
                        },
                    )(),
                ):
                    await pilot.press("y")
                    assert await _wait_event(exe_started)
                    await pilot.pause()
                    assert _ui_state(app) == UIState.EXECUTING
                    await pilot.press("f3")
                    await pilot.pause()
                    assert not isinstance(app.screen, AliasScreen)
                    exe_release.set()
                    await asyncio.wait_for(app.workers.wait_for_complete(), timeout=5)
                    await pilot.pause()

                assert _ui_state(app) == UIState.IDLE
        finally:
            gen_release.set()
            exp_release.set()
            exe_release.set()

    asyncio.run(_test())


def test_stale_rename_source_modified_and_target_deleted_requires_reconfirmation(
    tmp_path: Path,
) -> None:
    """After stale rename warning, pressing Enter must not drop external A updates."""

    async def _test() -> None:
        alias_service = _make_alias_service(tmp_path)
        alias_a = alias_service.create_alias("alias_a", "echo a1", description="desc a")
        alias_b = alias_service.create_alias("alias_b", "echo b1")
        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test() as pilot:
            await pilot.press("f3", "e")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)

            # Rename alias_a -> alias_b -> prompts overwrite confirm.
            app.screen.query_one("#alias-name", Input).value = "alias_b"
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)

            # Another session modifies alias_a AND deletes alias_b.
            alias_service.update_alias(alias_a.alias_id, command="echo a2-external")
            alias_service.delete_alias(alias_b.alias_id)

            # First Y detects stale snapshot and warns without writing.
            await pilot.press("y")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            err = app.screen.query_one("#alias-form-error", Static)
            assert err.display is True
            assert "echo a2-external" in str(err.content)

            # Pressing Enter MUST NOT silently overwrite alias_a's external update.
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            detail = str(app.screen.query_one("#alias-confirm-detail", Static).content)
            assert "echo a2-external" in detail
            assert "alias_b" in detail

            # Cancelling keeps alias_a's external update intact on disk.
            await pilot.press("n")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            current_a = alias_service.get_alias("alias_a")
            assert current_a is not None
            assert current_a.command == "echo a2-external"
            assert alias_service.get_alias("alias_b") is None

            # If alias_a changes AGAIN before Y, atomic check blocks overwrite again.
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            alias_service.update_alias(alias_a.alias_id, command="echo a3-external")
            await pilot.press("y")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            assert "echo a3-external" in str(err.content)
            still_a = alias_service.get_alias("alias_a")
            assert still_a is not None
            assert still_a.command == "echo a3-external"

            # Explicit re-confirmation against a3 succeeds cleanly.
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            await pilot.press("y")
            await pilot.pause()
            assert isinstance(app.screen, AliasScreen)
            renamed = alias_service.get_alias("alias_b")
            assert renamed is not None
            assert renamed.alias_id == alias_a.alias_id
            assert renamed.command == "echo a1"

    asyncio.run(_test())


def test_delete_confirmation_refuses_to_delete_externally_modified_alias(
    tmp_path: Path,
) -> None:
    """Confirming delete after external edit must not delete the newer version."""

    async def _test() -> None:
        alias_service = _make_alias_service(tmp_path)
        target = alias_service.create_alias("keepme", "echo original")
        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test() as pilot:
            await pilot.press("f3", "d")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)

            # Another session updates the alias while delete confirmation is open.
            alias_service.update_alias(target.alias_id, command="echo updated")

            await pilot.press("y")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            status = app.screen.query_one("#alias-status", Static)
            assert status.display is True
            assert DELETE_STALE_ALIAS_MESSAGE in str(status.content)
            assert "echo updated" in str(
                app.screen.query_one("#alias-detail", Static).content
            )
            persisted = alias_service.get_alias("keepme")
            assert persisted is not None
            assert persisted.command == "echo updated"

            # Re-opening D shows the updated version and confirming Y deletes it.
            await pilot.press("d")
            await pilot.pause()
            assert isinstance(app.screen, AliasConfirmScreen)
            assert "echo updated" in str(
                app.screen.query_one("#alias-confirm-detail", Static).content
            )
            await pilot.press("y")
            await pilot.pause()
            assert alias_service.list_aliases() == []

    asyncio.run(_test())


def test_edit_preserves_trailing_space_and_sends_only_modified_fields(
    tmp_path: Path,
) -> None:
    """Trailing escaped Bash space is preserved and unchanged fields are omitted."""

    async def _test() -> None:
        alias_service = _make_alias_service(tmp_path)
        trailing_cmd = "printf '%s' hello\\ "
        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test() as pilot:
            # Create alias with escaped trailing space directly in form.
            await pilot.press("f3", "n")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            app.screen.query_one("#alias-name", Input).value = "greet_space"
            app.screen.query_one("#alias-command", Input).value = trailing_cmd
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            saved = alias_service.get_alias("greet_space")
            assert saved is not None
            assert saved.command == trailing_cmd

            # Open edit and save without modifying any field -> none sent, cmd intact.
            with patch.object(
                alias_service, "update_alias", wraps=alias_service.update_alias
            ) as spy_update:
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, AliasFormScreen)
                await pilot.press("enter")
                await pilot.pause()

            assert spy_update.call_count == 1
            _, kwargs = spy_update.call_args
            assert kwargs["alias_name"] is None
            assert kwargs["command"] is None
            assert "description" not in kwargs
            after_noop = alias_service.get_alias("greet_space")
            assert after_noop is not None
            assert after_noop.command == trailing_cmd

            # Edit ONLY description -> alias_name and command stay None, cmd intact.
            with patch.object(
                alias_service, "update_alias", wraps=alias_service.update_alias
            ) as spy_update2:
                await pilot.press("e")
                await pilot.pause()
                assert isinstance(app.screen, AliasFormScreen)
                app.screen.query_one("#alias-description", Input).value = "new note"
                await pilot.press("enter")
                await pilot.pause()

            assert spy_update2.call_count == 1
            _, kwargs2 = spy_update2.call_args
            assert kwargs2["alias_name"] is None
            assert kwargs2["command"] is None
            assert kwargs2["description"] == "new note"
            after_desc = alias_service.get_alias("greet_space")
            assert after_desc is not None
            assert after_desc.command == trailing_cmd
            assert after_desc.description == "new note"

    asyncio.run(_test())


def test_multiline_paste_in_alias_form_reports_error_instead_of_truncating(
    tmp_path: Path,
) -> None:
    """Pasting multi-line content errors immediately instead of saving line 1 only."""

    async def _test() -> None:
        alias_service = _make_alias_service(tmp_path)
        app = _make_app(tmp_path, alias_service=alias_service)

        async with app.run_test() as pilot:
            await pilot.press("f3", "n")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)

            name_input = app.screen.query_one("#alias-name", Input)
            cmd_input = app.screen.query_one("#alias-command", Input)
            err = app.screen.query_one("#alias-form-error", Static)

            # Multi-line paste into #alias-name errors immediately and leaves it empty.
            name_input.post_message(events.Paste("first_name\nsecond_name"))
            await pilot.pause()
            assert name_input.value == ""
            assert err.display is True
            assert MULTILINE_NAME_ERROR_MESSAGE in str(err.content)

            # Type valid name, then paste two-line Bash command into #alias-command.
            name_input.value = "multi_test"
            cmd_input.focus()
            await pilot.pause()
            cmd_input.post_message(events.Paste("echo first\necho second"))
            await pilot.pause()

            assert cmd_input.value == ""
            assert err.display is True
            assert MULTILINE_COMMAND_ERROR_MESSAGE in str(err.content)

            # Pressing Enter must NOT silently save "echo first".
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, AliasFormScreen)
            assert alias_service.list_aliases() == []

            # Single-line paste still works normally and saves cleanly.
            cmd_input.post_message(events.Paste("echo single"))
            await pilot.pause()
            assert cmd_input.value == "echo single"
            await pilot.press("enter")
            await pilot.pause()

            assert isinstance(app.screen, AliasScreen)
            saved = alias_service.get_alias("multi_test")
            assert saved is not None
            assert saved.command == "echo single"

    asyncio.run(_test())
