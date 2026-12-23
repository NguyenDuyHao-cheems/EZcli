"""Interactive Textual terminal interface for EZcli."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from dataclasses import replace
from enum import StrEnum
from typing import TextIO
from urllib.error import URLError

from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.message import Message
from textual.screen import ModalScreen
from textual.widget import Widget
from textual.widgets import Button, Input, OptionList, Static, TextArea
from textual.widgets.option_list import Option

from ezcli.application import CommandService, PreparedCommand
from ezcli.context import format_shell_path
from ezcli.domain.models import (
    CommandAlias,
    ExecutionResult,
    ExecutionStatus,
    SafetyLevel,
)
from ezcli.plugins import handle_plugin_command
from ezcli.safety import AliasService, AliasStore
from ezcli.storage import (
    HistoryEntryView,
    HistoryRecord,
    HistoryService,
    StorageError,
)
from ezcli.tui.alias_screen import (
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
    format_alias_detail,
    format_alias_row,
    format_alias_storage_error,
)
from ezcli.tui.commands import SLASH_COMMANDS
from ezcli.tui.history_screen import (
    EMPTY_HISTORY_MESSAGE,
    MISSING_HISTORY_MESSAGE,
    NO_MATCH_HISTORY_MESSAGE,
    HistoryScreen,
    format_history_detail,
    format_history_row,
)

__all__ = [
    "ALIAS_CREATED_MESSAGE",
    "ALIAS_DELETED_MESSAGE",
    "ALIAS_UPDATED_MESSAGE",
    "AliasConfirmScreen",
    "AliasFormScreen",
    "AliasScreen",
    "CHANGED_ALIAS_MESSAGE",
    "CommandOptionList",
    "CommandSelected",
    "ConfirmScreen",
    "DELETE_STALE_ALIAS_MESSAGE",
    "EMPTY_ALIASES_MESSAGE",
    "EMPTY_HISTORY_MESSAGE",
    "EZcliApp",
    "HistoryScreen",
    "MALFORMED_ALIASES_MESSAGE",
    "MISSING_ALIAS_MESSAGE",
    "MISSING_HISTORY_MESSAGE",
    "MULTILINE_COMMAND_ERROR_MESSAGE",
    "MULTILINE_NAME_ERROR_MESSAGE",
    "ModifyScreen",
    "NO_MATCH_HISTORY_MESSAGE",
    "OLLAMA_UNAVAILABLE_MESSAGE",
    "OVERWRITE_CONFIRM_MESSAGE",
    "PromptSubmitted",
    "PromptTextArea",
    "UIState",
    "format_alias_detail",
    "format_alias_row",
    "format_alias_storage_error",
    "format_history_detail",
    "format_history_row",
    "format_llm_error",
    "get_command_list",
    "handle_history_command",
    "run",
    "should_show_command_menu",
]

SLASH_PREFIX_RE = re.compile(r"/\S*")

OLLAMA_UNAVAILABLE_MESSAGE = (
    "Không thể kết nối đến dịch vụ Ollama. Vui lòng kiểm tra tiến trình trên máy."
)

_DEFAULT_ACTIONS_HINT = (
    "[E]xecute, [M]odify, [D]escribe, [A]bort | F2: Lịch sử | F3: Alias | Ctrl+Q: Thoát"
)
_BLOCKED_ACTIONS_HINT = "[D]escribe, [A]bort | Đã khóa thực thi và sửa (BLOCKED)"
_BUSY_CANCELABLE_HINT = "Đang xử lý... [Esc]/[A] Hủy chờ | Ctrl+Q: Thoát"
_EXECUTING_HINT = "Đang thực thi lệnh Bash... (chờ hoàn tất)"

_OLLAMA_CONNECTION_MARKERS = (
    "could not connect to ollama",
    "timed out",
    "ollama is not running",
    "connection refused",
    "không thể kết nối đến dịch vụ ollama",
)


class UIState(StrEnum):
    """Explicit state machine for the main UC01 TUI flow."""

    IDLE = "idle"
    GENERATING = "generating"
    REVIEW = "review"
    EXPLAINING = "explaining"
    MODIFYING = "modifying"
    CONFIRMING = "confirming"
    EXECUTING = "executing"


def format_llm_error(exc: BaseException) -> str:
    """Normalize Ollama connection/timeout failures to the PA04 TC-04 message."""
    if isinstance(exc, (ConnectionError, TimeoutError, URLError)) or bool(
        getattr(exc, "is_connection_error", False)
    ):
        return OLLAMA_UNAVAILABLE_MESSAGE

    detail = str(exc).strip()
    lowered = detail.lower()
    if any(marker in lowered for marker in _OLLAMA_CONNECTION_MARKERS):
        return OLLAMA_UNAVAILABLE_MESSAGE

    return detail or "Không thể sinh lệnh."


def should_show_command_menu(text: str) -> bool:
    """Chỉ hiện menu khi đang gõ dở tên lệnh (chưa có khoảng trắng/tham số)."""
    return SLASH_PREFIX_RE.fullmatch(text) is not None


def get_command_list(widget: Widget) -> CommandOptionList | None:
    """Lấy menu nếu còn trên màn hình; trả None khi TUI đang đóng."""
    try:
        return widget.app.query_one("#command-list", CommandOptionList)
    except NoMatches:
        return None


def _safety_style(level: SafetyLevel) -> tuple[str, str]:
    """Return (label, Rich color) for a safety level."""
    if level == SafetyLevel.SAFE:
        return "SAFE", "green"
    if level == SafetyLevel.WARNING:
        return "WARNING", "yellow"
    return "BLOCKED", "red"


class CommandOptionList(OptionList):
    """OptionList cho slash commands. Enter chỉ chọn khi danh sách có focus."""

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            event.stop()
            event.prevent_default()
            if self.highlighted is not None:
                option = self.get_option_at_index(self.highlighted)
                if option and option.id:
                    self.app.post_message(CommandSelected(str(option.id)))
            return
        if event.key == "escape":
            event.stop()
            event.prevent_default()
            self.display = False
            self.app.query_one("#prompt", TextArea).focus()
            return
        await super()._on_key(event)


class CommandSelected(Message):
    """Người dùng chọn một lệnh từ CommandOptionList."""

    def __init__(self, command: str) -> None:
        super().__init__()
        self.command = command


class PromptTextArea(TextArea):
    """Text area for prompt input (scrollbar defaults to the right)."""

    async def _on_key(self, event: events.Key) -> None:
        """Enter luôn gửi prompt, trừ khi prompt chỉ là "/" (mở menu)."""
        if self.id == "prompt":
            command_list = get_command_list(self)
            menu_open = command_list is not None and command_list.display

            if command_list is not None and menu_open and event.key == "escape":
                event.stop()
                event.prevent_default()
                command_list.display = False
                self.focus()
                return

            if command_list is not None and menu_open and event.key == "down":
                event.stop()
                event.prevent_default()
                command_list.highlighted = 0
                command_list.focus()
                return

            if event.key == "enter":
                event.stop()
                event.prevent_default()
                if command_list is not None and menu_open and self.text.strip() == "/":
                    # Chưa có lệnh nào để gửi: chuyển sang chọn trong menu.
                    command_list.highlighted = 0
                    command_list.focus()
                    return
                if command_list is not None and menu_open:
                    command_list.display = False
                self.post_message(PromptSubmitted(self.text))
                return

        await super()._on_key(event)


class PromptSubmitted(Message):
    """Message emitted when the main prompt is submitted."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text


class EZcliApp(App[None]):
    """Interactive terminal interface for EZcli."""

    TITLE = "EZcli"
    SUB_TITLE = "Local Bash Command Assistant (Ollama)"

    CSS = """

    Screen {
        padding: 1 2;
        background: transparent;
    }

    #prompt {
        height: 5;
        min-height: 2;
        margin: 0 0 1 0;
        padding: 0 1;

    }

    #command-list {
        height: auto;
        max-height: 5;
        margin-bottom: 1;
        display: none;
    }

    #result-scroll {
        height: 1fr;
        border: round $primary;
        padding: 0 1;
        margin-bottom: 0;
    }

    #result {
        width: 100%;
        height: auto;
    }

    #actions {
        height: auto;
        color: $text-muted;
        padding: 0 1;
    }
    """

    BINDINGS = [
        Binding("ctrl+q", "quit", "Quit", priority=True, show=False),
        Binding("f2", "open_history", "History", show=False),
        Binding("f3", "open_aliases", "Aliases", show=False),
        Binding("e", "execute_action", "Execute"),
        Binding("m", "modify_action", "Modify"),
        Binding("d", "describe_action", "Describe"),
        Binding("a", "abort_action", "Abort"),
        Binding("escape", "escape_action", "Cancel", show=False),
    ]

    def __init__(
        self,
        *,
        service: CommandService | None = None,
        history_service: HistoryService | None = None,
        alias_service: AliasService | None = None,
    ) -> None:
        super().__init__()
        self.service = service or CommandService()
        self.history_service = history_service or HistoryService(
            self.service.history_store
        )
        self.alias_service = alias_service or AliasService(
            AliasStore(history_path=self.service.history_store.path)
        )
        self._state: UIState = UIState.IDLE
        self._request_id: int = 0
        self._prepared: PreparedCommand | None = None
        self._last_prompt: str = ""
        self._is_selecting_command = False

    @property
    def state(self) -> UIState:
        """Current state in the UC01 interaction flow."""
        return self._state

    def compose(self) -> ComposeResult:
        """Build the application layout."""
        options = [
            Option(f"{cmd} - {desc}", id=cmd) for cmd, desc in SLASH_COMMANDS.items()
        ]
        with Vertical():
            shell_dir = format_shell_path()
            yield Static(f"> {shell_dir} ❯ Nhập yêu cầu để sinh lệnh Bash.\n")
            yield PromptTextArea(
                placeholder="Ví dụ: liệt kê các file trong thư mục hiện tại",
                id="prompt",
            )
            yield CommandOptionList(*options, id="command-list")
            with VerticalScroll(id="result-scroll"):
                yield Static(
                    "Lệnh được sinh ra sẽ hiển thị tại đây.",
                    id="result",
                    markup=True,
                )

            yield Static(
                _DEFAULT_ACTIONS_HINT,
                id="actions",
                markup=False,
            )

    def _next_request_id(self) -> int:
        self._request_id += 1
        return self._request_id

    def _is_busy(self) -> bool:
        return self._state in {
            UIState.GENERATING,
            UIState.EXPLAINING,
            UIState.EXECUTING,
        }

    def _is_modal_active(self) -> bool:
        return self._state in {
            UIState.CONFIRMING,
            UIState.MODIFYING,
        } or isinstance(self.screen, ModalScreen)

    def _matches_prepared_request(
        self,
        request_id: int,
        command: str,
        context_id: str | None,
    ) -> bool:
        if request_id != self._request_id or self._prepared is None:
            return False
        if self._prepared.generated.command != command:
            return False
        if context_id is not None:
            return (
                self._prepared.context is not None
                and self._prepared.context.context_id == context_id
            )
        return True

    def _refresh_actions(self) -> None:
        """Keep the bottom keyboard hint aligned with current UI state."""
        actions = self.query_one("#actions", Static)
        if self._state == UIState.EXECUTING:
            actions.update(_EXECUTING_HINT)
            return
        if self._state in {UIState.GENERATING, UIState.EXPLAINING}:
            actions.update(_BUSY_CANCELABLE_HINT)
            return
        if (
            self._prepared is not None
            and self._prepared.safety.level == SafetyLevel.BLOCKED
        ):
            actions.update(_BLOCKED_ACTIONS_HINT)
            return
        actions.update(_DEFAULT_ACTIONS_HINT)

    def _update_result(self, content: str | Text) -> None:
        """Update the scrollable result area."""
        self.query_one("#result", Static).update(content)

    def _render_prepared(
        self,
        prepared: PreparedCommand,
        *,
        explanation: str | None = None,
        explanation_error: str | None = None,
    ) -> Text:
        """Build formatted review text with safety badge, reasons, and cwd."""
        label, color = _safety_style(prepared.safety.level)
        directory = prepared.context.working_directory if prepared.context else ""
        current_dir = format_shell_path(directory or None)

        text = Text()
        text.append("Mức an toàn: ")
        text.append(f"[{label}]", style=f"bold {color}")
        text.append("\nCâu lệnh Bash:\n")
        text.append(prepared.generated.command, style=color)

        if prepared.safety.reasons:
            reason_heading = (
                "Lý do bị chặn:"
                if prepared.safety.level == SafetyLevel.BLOCKED
                else "Lý do cảnh báo:"
            )
            text.append(f"\n\n{reason_heading}\n", style=f"bold {color}")
            for reason in prepared.safety.reasons:
                text.append(f"- {reason}\n", style=color)

        if explanation:
            text.append("\nGiải thích:\n", style="bold")
            text.append(explanation)
        elif explanation_error:
            text.append(f"\n[Lỗi]: {explanation_error}", style="red")

        text.append(f"\n\nThư mục hiện tại: {current_dir} ❯", style="dim")
        return text

    def _dispatch_to_ui(self, callback: Callable[..., object], *args: object) -> None:
        """Invoke a UI callback from a worker thread if the app is still running."""
        if not self.is_running:
            return
        try:
            self.call_from_thread(callback, *args)
        except RuntimeError:
            return

    def _reset_to_idle(self, *, prompt_text: str = "") -> None:
        """Clear active command state and restore focus to prompt input."""
        self._prepared = None
        if not prompt_text:
            self._last_prompt = ""
        self._state = UIState.IDLE

        command_list = get_command_list(self.screen)
        if command_list is not None:
            command_list.display = False

        prompt_widget = self.query_one("#prompt", TextArea)
        suppress_menu = bool(prompt_text)
        if suppress_menu:
            self._is_selecting_command = True
        prompt_widget.load_text(prompt_text)
        prompt_widget.disabled = False
        prompt_widget.focus()
        if prompt_text:
            prompt_widget.move_cursor(prompt_widget.document.end)
        if suppress_menu:
            self.call_after_refresh(setattr, self, "_is_selecting_command", False)
        self._refresh_actions()

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        """Hiện/ẩn menu theo nội dung prompt (an toàn khi TUI đang đóng)."""
        if self._is_selecting_command or event.text_area.id != "prompt":
            return
        if self._state != UIState.IDLE:
            return
        command_list = get_command_list(event.text_area)
        if command_list is None:
            return
        command_list.display = should_show_command_menu(event.text_area.text)

    def on_command_selected(self, message: CommandSelected) -> None:
        """Điền lệnh, ẩn menu, trả focus và đặt con trỏ ở cuối."""
        command_list = get_command_list(self.screen)
        prompt_widget = self.query_one("#prompt", TextArea)
        if command_list is not None:
            command_list.display = False

        self._is_selecting_command = True
        prompt_widget.load_text(message.command)
        prompt_widget.move_cursor(prompt_widget.document.end)
        prompt_widget.focus()
        self.call_after_refresh(setattr, self, "_is_selecting_command", False)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Generate a command when Enter is pressed in the prompt."""
        if (
            self._is_busy()
            or self._is_modal_active()
            or event.input.id == "modified-command"
        ):
            return
        prompt = event.value.strip()
        if prompt:
            self._handle_generation(prompt)

    def on_prompt_submitted(self, event: PromptSubmitted) -> None:
        """Generate a command when Enter is pressed in the prompt."""
        if self._is_busy():
            return
        prompt = event.text.strip()
        if prompt:
            self._handle_generation(prompt)

    def action_execute_action(self) -> None:
        """Start the execute workflow for the prepared command."""
        if self._is_busy() or self._is_modal_active() or self._prepared is None:
            return
        if self._prepared.safety.level == SafetyLevel.BLOCKED:
            notice = Text("Lệnh bị chặn và không thể thực thi.\n\n", style="bold red")
            notice.append_text(
                self._render_prepared(
                    self._prepared,
                    explanation=self._prepared.generated.explanation or None,
                )
            )
            self._update_result(notice)
            return
        self._state = UIState.CONFIRMING
        self.push_screen(ConfirmScreen(self._prepared), self._on_confirmation)

    def action_modify_action(self) -> None:
        """Open the command editor for SAFE or WARNING commands."""
        if self._is_busy() or self._is_modal_active() or self._prepared is None:
            return
        if self._prepared.safety.level == SafetyLevel.BLOCKED:
            return
        self._state = UIState.MODIFYING
        self.push_screen(ModifyScreen(self._prepared), self._on_modified)

    def action_describe_action(self) -> None:
        """Request and show a description for the prepared command."""
        if self._is_busy() or self._is_modal_active() or self._prepared is None:
            return
        request_id = self._next_request_id()
        command = self._prepared.generated.command
        context_id = (
            self._prepared.context.context_id
            if self._prepared.context is not None
            else None
        )
        self._state = UIState.EXPLAINING
        self._refresh_actions()
        self._update_result("Đang tạo mô tả...")
        self.run_worker(
            lambda: self._explain_in_background(request_id, command, context_id),
            thread=True,
        )

    def _explain_in_background(
        self,
        request_id: int,
        command: str,
        context_id: str | None,
    ) -> None:
        """Request an explanation without blocking the Textual event loop."""
        try:
            explanation = self.service.explain_command(command)
        except Exception as exc:
            self._dispatch_to_ui(
                self._show_explanation_error,
                request_id,
                command,
                context_id,
                format_llm_error(exc),
            )
            return
        self._dispatch_to_ui(
            self._show_explanation,
            request_id,
            command,
            context_id,
            explanation,
        )

    def _show_explanation(
        self,
        request_id: int,
        command: str,
        context_id: str | None,
        explanation: str,
    ) -> None:
        """Render an explanation if the request and command are still current."""
        if not self._matches_prepared_request(request_id, command, context_id):
            return
        assert self._prepared is not None
        updated = replace(
            self._prepared,
            generated=replace(self._prepared.generated, explanation=explanation),
        )
        self._prepared = updated
        self._state = UIState.REVIEW
        self._refresh_actions()
        self._update_result(self._render_prepared(updated, explanation=explanation))

    def _show_explanation_error(
        self,
        request_id: int,
        command: str,
        context_id: str | None,
        error: str,
    ) -> None:
        """Render an explanation error if the request and command are still current."""
        if not self._matches_prepared_request(request_id, command, context_id):
            return
        assert self._prepared is not None
        self._state = UIState.REVIEW
        self._refresh_actions()
        self._update_result(
            self._render_prepared(self._prepared, explanation_error=error)
        )

    def action_open_history(self) -> None:
        """Open the dedicated History screen from IDLE or REVIEW."""
        if self._is_busy() or self._is_modal_active():
            return
        command_list = get_command_list(self.screen)
        if command_list is not None:
            command_list.display = False
        self.push_screen(
            HistoryScreen(self.history_service),
            self._on_history_selected,
        )

    def _on_history_selected(self, record: HistoryRecord | None) -> None:
        """Reload a chosen history entry into REVIEW or keep the prior state."""
        if record is None:
            if self._state == UIState.IDLE:
                prompt_widget = self.query_one("#prompt", TextArea)
                if not prompt_widget.disabled:
                    prompt_widget.focus()
            return

        self._next_request_id()
        try:
            prepared = self.service.prepare_existing_command(
                record.command,
                prompt=record.prompt,
            )
        except StorageError as exc:
            self._show_safety_error(exc)
            return

        self._last_prompt = record.prompt
        self._state = UIState.REVIEW
        self.query_one("#prompt", TextArea).load_text(record.prompt)
        self._show_result(prepared)

    def action_open_aliases(self) -> None:
        """Open the dedicated Alias management screen from IDLE or REVIEW."""
        if self._is_busy() or self._is_modal_active():
            return
        command_list = get_command_list(self.screen)
        if command_list is not None:
            command_list.display = False
        self.push_screen(
            AliasScreen(self.alias_service),
            self._on_alias_selected,
        )

    def _on_alias_selected(self, alias: CommandAlias | None) -> None:
        """Reload a chosen alias into REVIEW or preserve the previous UI state."""
        if alias is None:
            if self._state == UIState.IDLE:
                prompt_widget = self.query_one("#prompt", TextArea)
                if not prompt_widget.disabled:
                    prompt_widget.focus()
            return

        alias_prompt = f"alias:{alias.alias_name}"
        self._next_request_id()
        try:
            prepared = self.service.prepare_existing_command(
                alias.command,
                prompt=alias_prompt,
            )
        except StorageError as exc:
            self._show_safety_error(exc)
            return

        self._last_prompt = alias_prompt
        self._state = UIState.REVIEW
        self.query_one("#prompt", TextArea).load_text(alias_prompt)
        self._show_result(prepared)

    def action_escape_action(self) -> None:
        """Handle Esc on the main screen without interrupting execution."""
        if self._state == UIState.EXECUTING or self._is_modal_active():
            return
        if self._state in {UIState.GENERATING, UIState.EXPLAINING, UIState.REVIEW}:
            self.action_abort_action()

    def action_abort_action(self) -> None:
        """Abort current workflow or cancel waiting for a non-execution worker."""
        if self._state == UIState.EXECUTING or self._is_modal_active():
            return

        if self._state == UIState.IDLE and self._prepared is None:
            return

        if self._state == UIState.GENERATING:
            self._next_request_id()
            restored = self._last_prompt
            self._reset_to_idle(prompt_text=restored)
            self._update_result(
                "Đã hủy chờ sinh lệnh. Nhập yêu cầu mới rồi nhấn Enter."
            )
            return

        if self._state == UIState.EXPLAINING and self._prepared is not None:
            self._next_request_id()
            self._show_result(self._prepared)
            return

        self._next_request_id()
        self._reset_to_idle()
        self._update_result("Đã hủy. Nhập yêu cầu mới rồi nhấn Enter.")

    def _handle_generation(self, prompt: str) -> None:
        """Generate a command through the configured command service."""
        cleaned_prompt = prompt.strip()
        if not cleaned_prompt or self._is_busy():
            return

        command_list = get_command_list(self.screen)
        if command_list is not None:
            command_list.display = False

        if cleaned_prompt == "/history":
            prompt_widget = self.query_one("#prompt", TextArea)
            prompt_widget.load_text("")
            self.action_open_history()
            return

        if cleaned_prompt == "/alias":
            prompt_widget = self.query_one("#prompt", TextArea)
            prompt_widget.load_text("")
            self.action_open_aliases()
            return

        if cleaned_prompt == "/plugin" or cleaned_prompt.startswith("/plugin "):
            self._handle_plugin(cleaned_prompt)
            return

        request_id = self._next_request_id()
        self._last_prompt = prompt
        self._prepared = None
        self._state = UIState.GENERATING
        prompt_widget = self.query_one("#prompt", TextArea)
        prompt_widget.load_text("Đang xử lý...")
        prompt_widget.disabled = True
        self._refresh_actions()
        self.run_worker(
            lambda: self._prepare_in_background(request_id, prompt),
            thread=True,
        )

    def _prepare_in_background(self, request_id: int, prompt: str) -> None:
        """Prepare a command without blocking the Textual event loop."""
        try:
            prepared = self.service.prepare_command(prompt)
        except Exception as exc:
            self._dispatch_to_ui(
                self._show_generation_error,
                request_id,
                prompt,
                format_llm_error(exc),
            )
            return

        self._dispatch_to_ui(
            self._show_prepared_result,
            request_id,
            prompt,
            prepared,
        )

    def _show_generation_error(
        self,
        request_id: int,
        prompt: str,
        error: str,
    ) -> None:
        """Restore the prompt and show a generation error if still current."""
        if request_id != self._request_id:
            return
        self._reset_to_idle(prompt_text=prompt)
        self._update_result(Text(f"[Lỗi]: {error}", style="red"))

    def _show_safety_error(
        self,
        error: StorageError,
        prepared: PreparedCommand | None = None,
        request_id: int | None = None,
    ) -> None:
        """Surface safety storage failures and restore an actionable UI state."""
        if request_id is not None and request_id != self._request_id:
            return
        if prepared is not None:
            self._prepared = prepared
        self._state = UIState.REVIEW if self._prepared is not None else UIState.IDLE
        self._refresh_actions()

        message = Text(
            f"[Lỗi]: Không thể kiểm tra an toàn của lệnh ({error}).\n\n",
            style="red",
        )
        if self._prepared is not None:
            message.append_text(
                self._render_prepared(
                    self._prepared,
                    explanation=self._prepared.generated.explanation or None,
                )
            )
        else:
            prompt_widget = self.query_one("#prompt", TextArea)
            if not prompt_widget.disabled:
                prompt_widget.focus()
        self._update_result(message)

    def _request_updated_safety_confirmation(
        self,
        request_id: int,
        prepared: PreparedCommand,
    ) -> None:
        """Show and confirm a warning that changed after the previous review."""
        if request_id != self._request_id:
            return
        self._prepared = prepared
        self._state = UIState.CONFIRMING
        self._refresh_actions()

        message = Text(
            "Quy tắc cảnh báo đã thay đổi; vui lòng xem lại trước khi thực thi.\n\n",
            style="yellow",
        )
        message.append_text(
            self._render_prepared(
                prepared,
                explanation=prepared.generated.explanation or None,
            )
        )
        self._update_result(message)
        self.push_screen(ConfirmScreen(prepared), self._on_confirmation)

    def _show_prepared_result(
        self,
        request_id: int,
        prompt: str,
        prepared: PreparedCommand,
    ) -> None:
        """Restore the prompt text and show the prepared command if still current."""
        if request_id != self._request_id:
            return
        prompt_widget = self.query_one("#prompt", TextArea)
        prompt_widget.load_text(prompt)
        self._show_result(prepared)

    def _handle_plugin(self, prompt: str) -> None:
        """Process /plugin slash commands (list, install, remove)."""
        self._next_request_id()
        parts = prompt.split()
        args = parts[1:]
        result = handle_plugin_command(args)

        self._last_prompt = prompt
        if result.command:
            try:
                prepared = self.service.prepare_existing_command(
                    result.command,
                    prompt=prompt,
                )
            except StorageError as exc:
                self._show_safety_error(exc)
                return
            context = prepared.context
            safety = prepared.safety
            self._prepared = prepared
            self._state = UIState.REVIEW
            self.query_one("#prompt", TextArea).disabled = True
            self._refresh_actions()
            directory = format_shell_path(
                context.working_directory
                if context and context.working_directory
                else None
            )
            label, color = _safety_style(safety.level)
            text = Text()
            text.append(f"[{label}] ", style=f"bold {color}")
            text.append(result.message)
            if safety.reasons:
                heading = (
                    "Lý do bị chặn:"
                    if safety.level == SafetyLevel.BLOCKED
                    else "Lý do cảnh báo:"
                )
                text.append(f"\n\n{heading}\n", style=f"bold {color}")
                for reason in safety.reasons:
                    text.append(f"- {reason}\n", style=color)
            action_note = (
                "Lệnh bị chặn và không thể thực thi."
                if safety.level == SafetyLevel.BLOCKED
                else "Nhấn 'e' để thực thi lệnh này."
            )
            text.append(f"\n\nThư mục hiện tại: {directory} ❯\n", style="dim")
            text.append(
                action_note, style=color if safety.level == SafetyLevel.BLOCKED else ""
            )
            self._update_result(text)
        else:
            self._prepared = None
            self._state = UIState.IDLE
            self.query_one("#prompt", TextArea).disabled = False
            self._refresh_actions()
            self._update_result(Text(result.message))

    def _show_result(self, prepared: PreparedCommand) -> None:
        """Display a prepared command, its safety label/reasons, and actions."""
        self._prepared = prepared
        self._state = UIState.REVIEW
        self.query_one("#prompt", TextArea).disabled = True
        self._refresh_actions()
        self._update_result(
            self._render_prepared(
                prepared,
                explanation=prepared.generated.explanation or None,
            )
        )

    def _on_modified(self, command: str | None) -> None:
        """Apply an edited command, preserve context, and re-check safety."""
        if self._prepared is None:
            self._state = UIState.IDLE
            self._refresh_actions()
            return
        if command is None:
            self._state = UIState.REVIEW
            self._refresh_actions()
            return
        try:
            updated = self.service.update_prepared_command(self._prepared, command)
        except ValueError as exc:
            self._state = UIState.REVIEW
            self._refresh_actions()
            cleaned = command.strip()
            error_msg = (
                "Lệnh không được để trống."
                if not cleaned
                else "Chỉ hỗ trợ một dòng lệnh Bash."
                if "\n" in cleaned or "\r" in cleaned
                else str(exc)
            )
            notice = Text(f"{error_msg}\n\n", style="red")
            notice.append_text(
                self._render_prepared(
                    self._prepared,
                    explanation=self._prepared.generated.explanation or None,
                )
            )
            self._update_result(notice)
            return
        except StorageError as exc:
            self._show_safety_error(exc, self._prepared)
            return
        self._show_result(updated)

    def _on_confirmation(self, confirmed: bool | None) -> None:
        """Handle execution confirmation or return back to review."""
        if not confirmed or self._prepared is None:
            if self._prepared is not None:
                self._show_result(self._prepared)
            else:
                self._state = UIState.IDLE
                self._refresh_actions()
                self._update_result("Đã hủy thực thi.")
            return

        if self._prepared.safety.level == SafetyLevel.BLOCKED:
            self._state = UIState.REVIEW
            self._refresh_actions()
            self._update_result(
                Text("Lệnh bị chặn và không thể thực thi.", style="red")
            )
            return

        prepared = self._prepared
        request_id = self._next_request_id()
        self._state = UIState.EXECUTING
        self._refresh_actions()
        self._update_result("Đang thực thi lệnh...")
        self.run_worker(
            lambda: self._execute_in_background(request_id, prepared),
            thread=True,
        )

    def _execute_in_background(
        self,
        request_id: int,
        prepared: PreparedCommand,
    ) -> None:
        """Run the confirmed command in a worker thread without freezing UI."""
        if sys.platform == "win32":
            try:
                stdout_stream: TextIO = sys.stdout
                stderr_stream: TextIO = sys.stderr
                if hasattr(stdout_stream, "reconfigure"):
                    stdout_stream.reconfigure(encoding="utf-8")
                if hasattr(stderr_stream, "reconfigure"):
                    stderr_stream.reconfigure(encoding="utf-8")
            except Exception:
                pass

        try:
            outcome = self.service.execute_prepared(prepared, confirmed=True)
        except StorageError as exc:
            self._dispatch_to_ui(
                self._show_safety_error,
                exc,
                prepared,
                request_id,
            )
            return

        result = outcome.result
        if (
            result.status == ExecutionStatus.CANCELLED
            and result.safety.level == SafetyLevel.WARNING
        ):
            updated = replace(prepared, safety=result.safety)
            self._dispatch_to_ui(
                self._request_updated_safety_confirmation,
                request_id,
                updated,
            )
            return

        self._dispatch_to_ui(
            self._show_execution_result,
            request_id,
            result,
            outcome.history_error,
        )

    def _show_execution_result(
        self,
        request_id: int,
        result: ExecutionResult,
        history_error: str | None,
    ) -> None:
        """Display command output, surface history save errors, and reset state."""
        if request_id != self._request_id:
            return

        output = result.stdout or ""
        if result.stderr:
            output = f"{output}\n{result.stderr}".strip()

        text = Text()
        text.append(f"Trạng thái: {result.status.value}\n")
        text.append(f"Mã thoát: {result.exit_code}")
        if output.strip():
            text.append(f"\n\n{output}")
        if history_error:
            text.append(
                f"\n\n[Cảnh báo]: Không thể lưu lịch sử thao tác ({history_error}).",
                style="yellow",
            )

        self._reset_to_idle()
        self._update_result(text)


class ConfirmScreen(ModalScreen[bool]):
    """Ask for explicit confirmation before executing a command."""

    BINDINGS = [
        Binding("y", "confirm_execution", "Xác nhận", show=False),
        Binding("n", "cancel_execution", "Hủy", show=False),
        Binding("escape", "cancel_execution", "Hủy", show=False),
    ]

    def __init__(self, prepared: PreparedCommand) -> None:
        super().__init__()
        self.prepared = prepared

    def compose(self) -> ComposeResult:
        if self.prepared.safety.level == SafetyLevel.WARNING:
            parts = [
                "CẢNH BÁO: lệnh này có thể ảnh hưởng đến hệ thống.",
                self.prepared.generated.command,
            ]
            if self.prepared.safety.reasons:
                reasons = "\n".join(
                    f"- {reason}" for reason in self.prepared.safety.reasons
                )
                parts.append(f"Lý do cảnh báo:\n{reasons}")
            parts.append("Bạn có hiểu rủi ro và vẫn muốn thực thi không? [Y/n]")
            message = "\n\n".join(parts)
            confirm_label = "Tôi hiểu, vẫn thực thi (Y)"
        else:
            message = (
                "Bạn có chắc muốn thực thi lệnh này?\n\n"
                f"{self.prepared.generated.command}\n\n"
                f"Mức an toàn: {self.prepared.safety.level.value.upper()}\n\n"
                "Nhấn [Y] để xác nhận hoặc [N]/[Esc] để hủy."
            )
            confirm_label = "Xác nhận thực thi (Y)"

        yield Static(message, markup=False)
        with Horizontal():
            yield Button(confirm_label, id="confirm", variant="error")
            yield Button("Hủy (N)", id="back")

    def on_mount(self) -> None:
        self.query_one("#back", Button).focus()

    def action_confirm_execution(self) -> None:
        self.dismiss(True)

    def action_cancel_execution(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm")


class ModifyScreen(ModalScreen[str | None]):
    """Collect an edited version of a generated command."""

    BINDINGS = [
        Binding("escape", "cancel_modify", "Quay lại", show=False),
    ]

    def __init__(self, prepared: PreparedCommand) -> None:
        super().__init__()
        self.prepared = prepared

    def compose(self) -> ComposeResult:
        yield Static("Sửa command rồi nhấn Enter để xác nhận, Esc để quay lại.")
        yield Input(value=self.prepared.generated.command, id="modified-command")
        with Horizontal():
            yield Button("Lưu", id="save", variant="primary")
            yield Button("Quay lại", id="back")

    def on_mount(self) -> None:
        self.query_one("#modified-command", Input).focus()

    def action_cancel_modify(self) -> None:
        self.dismiss(None)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self.dismiss(event.value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self.dismiss(self.query_one("#modified-command", Input).value)
        else:
            self.dismiss(None)


def handle_history_command(store: HistoryEntryView) -> str:
    """Đọc lịch sử từ store và định dạng thành chuỗi hiển thị lên TUI."""
    entries = store.load()
    if not entries:
        return "Lịch sử thao tác trống."

    lines = ["=== LỊCH SỬ THAO TÁC ==="]
    for idx, item in enumerate(entries, start=1):
        time_str = item.timestamp.strftime("%H:%M:%S")
        status_val = item.status.value
        safety_val = item.safety.value
        lines.append(
            f"[{idx}] {time_str} | Status: {status_val} | Safety: {safety_val}"
        )

        lines.append(f"    Prompt  : {item.prompt}")
        lines.append(f"    Command : {item.command}")
        if item.exit_code is not None:
            lines.append(f"    Exit Code: {item.exit_code}")
        lines.append("-" * 40)

    return "\n".join(lines)


def run() -> None:
    """Start the EZcli terminal interface."""
    EZcliApp().run()
