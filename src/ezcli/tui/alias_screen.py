"""Keyboard-first Alias management screens for UC03 (list, CRUD, confirm, reload)."""

from __future__ import annotations

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

from ezcli.domain.models import CommandAlias
from ezcli.safety import (
    AliasAlreadyExistsError,
    AliasConfirmation,
    AliasConfirmationStaleError,
    AliasNotFoundError,
    AliasService,
    AliasValidationError,
)
from ezcli.storage import StorageError, StorageErrorCode

EMPTY_ALIASES_MESSAGE = "Chưa có alias nào. Nhấn N để tạo alias mới."
MALFORMED_ALIASES_MESSAGE = "Tệp aliases.json sai định dạng JSON."
OVERWRITE_CONFIRM_MESSAGE = (
    "Tên alias này đã tồn tại. Bạn có muốn ghi đè lên câu lệnh cũ không?"
)
ALIAS_CREATED_MESSAGE = "Tạo alias thành công!"
ALIAS_UPDATED_MESSAGE = "Cập nhật alias thành công!"
ALIAS_DELETED_MESSAGE = "Đã xóa alias thành công."
MISSING_ALIAS_MESSAGE = "Alias đã chọn không còn tồn tại; danh sách đã được làm mới."
CHANGED_ALIAS_MESSAGE = (
    "Alias đã thay đổi ngoài phiên; danh sách đã được làm mới. "
    "Nhấn Enter lần nữa để nạp lệnh mới."
)
DELETE_STALE_ALIAS_MESSAGE = (
    "Alias đã thay đổi ngoài phiên nên chưa bị xóa; danh sách đã được làm mới. "
    "Nhấn D lần nữa để kiểm tra trước khi xóa."
)
MULTILINE_COMMAND_ERROR_MESSAGE = (
    "Chỉ hỗ trợ câu lệnh Bash một dòng; không thể dán nội dung nhiều dòng."
)
MULTILINE_NAME_ERROR_MESSAGE = "Tên alias không được chứa ký tự xuống dòng."

_ALIAS_HINT = (
    "[↑/↓] Chọn | [N] Tạo mới | [E] Sửa | [D] Xóa | [Enter] Nạp vào REVIEW | "
    "[PgUp/PgDn] Cuộn chi tiết | [Esc] Quay lại"
)
_NAME_ERROR_CODES = frozenset(
    {"EMPTY_ALIAS_NAME", "INVALID_ALIAS_NAME", "RESERVED_COMMAND_NAME"}
)


def format_alias_storage_error(exc: StorageError, *, saving: bool = False) -> str:
    """Format a storage error into a clear Vietnamese message without losing intent."""
    if exc.code == StorageErrorCode.JSON_MALFORMED:
        return MALFORMED_ALIASES_MESSAGE
    if exc.code == StorageErrorCode.WRITE_BLOCKED_CORRUPT:
        return (
            f"{MALFORMED_ALIASES_MESSAGE} "
            "Không thể ghi khi tệp cũ đang lỗi; tệp trên đĩa được giữ nguyên."
        )
    action = "lưu" if saving else "đọc"
    if exc.code == StorageErrorCode.PERMISSION_DENIED:
        return f"Không có quyền {action} tệp aliases.json ({exc.detail})."
    if exc.code == StorageErrorCode.IO:
        return f"Lỗi I/O khi {action} tệp aliases.json ({exc.detail})."
    return f"Không thể {action} tệp aliases.json ({exc})."


def format_alias_row(alias: CommandAlias) -> Text:
    """Format one alias list item showing name, command, and optional description."""
    summary_command = " ".join(alias.command.split())
    row = Text()
    row.append(alias.alias_name, style="bold cyan")
    row.append(" -> ")
    row.append(summary_command, style="green")
    if alias.description:
        summary_desc = " ".join(alias.description.split())
        row.append(f"\n  Mô tả: {summary_desc}", style="dim")
    return row


def format_alias_detail(alias: CommandAlias) -> Text:
    """Format full detail for the currently highlighted alias."""
    created_text = alias.created_at.astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    updated_text = alias.updated_at.astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    description_text = alias.description if alias.description else "(không có)"

    detail = Text()
    detail.append("Chi tiết alias\n", style="bold")
    detail.append("Tên alias : ")
    detail.append(f"{alias.alias_name}\n", style="bold cyan")
    detail.append("Câu lệnh  : ")
    detail.append(f"{alias.command}\n", style="green")
    detail.append(f"Mô tả     : {description_text}\n")
    detail.append(f"Tạo lúc   : {created_text}\n", style="dim")
    detail.append(f"Cập nhật  : {updated_text}", style="dim")
    if alias.source_history_id:
        detail.append(f"\nLịch sử   : {alias.source_history_id}", style="dim")
    return detail


class AliasConfirmScreen(ModalScreen[bool]):
    """Keyboard-first Y/N confirmation modal for alias overwrite and delete."""

    DEFAULT_CSS = """
    AliasConfirmScreen {
        align: center middle;
    }

    #alias-confirm-box {
        width: 80%;
        max-width: 88;
        height: auto;
        max-height: 90%;
        padding: 1 2;
        border: round $warning;
        background: $surface;
    }

    #alias-confirm-title {
        text-style: bold;
        margin-bottom: 1;
    }

    #alias-confirm-message {
        margin-bottom: 1;
    }

    #alias-confirm-detail {
        margin-bottom: 1;
    }

    #alias-confirm-actions {
        height: auto;
    }
    """

    BINDINGS = [
        Binding("y,Y", "confirm", "Đồng ý", priority=True, show=False),
        Binding("n,N", "cancel", "Hủy", priority=True, show=False),
        Binding("escape", "cancel", "Hủy", priority=True, show=False),
    ]

    def __init__(
        self,
        *,
        title: str,
        message: str,
        detail: Text | None = None,
        confirm_label: str = "Đồng ý (Y)",
        cancel_label: str = "Hủy (N)",
    ) -> None:
        super().__init__()
        self._title = title
        self._message = message
        self._detail = detail
        self._confirm_label = confirm_label
        self._cancel_label = cancel_label

    def compose(self) -> ComposeResult:
        confirm_box = VerticalScroll(id="alias-confirm-box")
        confirm_box.can_focus = False
        with confirm_box:
            yield Static(
                Text(self._title, style="bold yellow"),
                id="alias-confirm-title",
            )
            yield Static(Text(self._message), id="alias-confirm-message")
            if self._detail is not None:
                yield Static(self._detail, id="alias-confirm-detail")
            yield Static(
                Text("Nhấn [Y] để xác nhận hoặc [N]/[Esc] để hủy.", style="dim")
            )
            with Horizontal(id="alias-confirm-actions"):
                yield Button(
                    self._confirm_label,
                    id="alias-confirm-yes",
                    variant="error",
                )
                yield Button(self._cancel_label, id="alias-confirm-no")

    def on_mount(self) -> None:
        self.query_one("#alias-confirm-no", Button).focus()

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.dismiss(event.button.id == "alias-confirm-yes")


class _SingleLineAliasInput(Input):
    """Input that rejects multi-line paste instead of silently truncating it."""

    def on_paste(self, event: events.Paste) -> None:
        if "\n" in event.text or "\r" in event.text:
            event.stop()
            event.prevent_default()
            screen = self.screen
            if isinstance(screen, AliasFormScreen):
                screen.report_multiline_paste(self.id or "")


class AliasFormScreen(ModalScreen[CommandAlias | None]):
    """Keyboard-first create/edit form modal for a single CommandAlias."""

    DEFAULT_CSS = """
    AliasFormScreen {
        align: center middle;
    }

    #alias-form-box {
        width: 85%;
        max-width: 96;
        height: auto;
        max-height: 92%;
        padding: 0 2;
        border: round $primary;
        background: $surface;
    }

    #alias-form-title {
        text-style: bold;
        margin-bottom: 0;
    }

    .alias-field-label {
        height: auto;
    }

    #alias-name, #alias-command, #alias-description {
        margin-bottom: 0;
    }

    #alias-form-error {
        height: auto;
        margin-top: 1;
        display: none;
    }

    #alias-form-actions {
        height: auto;
        margin-top: 1;
    }

    #alias-form-hint {
        height: auto;
        color: $text-muted;
        margin-top: 0;
    }
    """

    BINDINGS = [
        Binding("escape", "cancel_form", "Hủy", show=False),
    ]

    def __init__(
        self,
        alias_service: AliasService,
        *,
        existing: CommandAlias | None = None,
    ) -> None:
        super().__init__()
        self._alias_service = alias_service
        self._existing = existing

    def compose(self) -> ComposeResult:
        title = (
            f"=== SỬA ALIAS: {self._existing.alias_name} ==="
            if self._existing is not None
            else "=== TẠO ALIAS MỚI ==="
        )
        initial_name = self._existing.alias_name if self._existing is not None else ""
        initial_command = self._existing.command if self._existing is not None else ""
        initial_description = (
            self._existing.description
            if self._existing is not None and self._existing.description is not None
            else ""
        )

        form_box = VerticalScroll(id="alias-form-box")
        form_box.can_focus = False
        with form_box:
            yield Static(Text(title, style="bold"), id="alias-form-title")
            yield Static("Tên alias (chữ, số, _ hoặc -):", classes="alias-field-label")
            yield _SingleLineAliasInput(
                value=initial_name,
                placeholder="Ví dụ: findpy",
                id="alias-name",
            )
            yield Static("Câu lệnh Bash:", classes="alias-field-label")
            yield _SingleLineAliasInput(
                value=initial_command,
                placeholder='Ví dụ: find . -name "*.py" -type f',
                id="alias-command",
            )
            yield Static("Mô tả (tùy chọn):", classes="alias-field-label")
            yield Input(
                value=initial_description,
                placeholder="Ghi chú công dụng của alias...",
                id="alias-description",
            )
            yield Static("", id="alias-form-error", markup=True)
            with Horizontal(id="alias-form-actions"):
                yield Button("Lưu (Enter)", id="alias-save", variant="primary")
                yield Button("Hủy (Esc)", id="alias-cancel")
            yield Static(
                "[Tab/Shift+Tab] Chuyển ô | [Enter] Lưu alias | [Esc] Hủy",
                id="alias-form-hint",
                markup=False,
            )

    def on_mount(self) -> None:
        self.query_one("#alias-name", Input).focus()

    def action_cancel_form(self) -> None:
        self.dismiss(None)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id not in {"alias-name", "alias-command", "alias-description"}:
            return
        event.stop()
        self._submit_form()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "alias-save":
            self._submit_form()
        else:
            self.dismiss(None)

    def _show_form_error(
        self,
        message: str,
        *,
        style: str = "red",
        focus_id: str | None = None,
    ) -> None:
        error_widget = self.query_one("#alias-form-error", Static)
        error_widget.update(Text(message, style=style))
        error_widget.display = True
        if focus_id is not None:
            self.query_one(f"#{focus_id}", Input).focus()

    def _clear_form_error(self) -> None:
        error_widget = self.query_one("#alias-form-error", Static)
        error_widget.update(Text(""))
        error_widget.display = False

    def report_multiline_paste(self, input_id: str) -> None:
        """Report multi-line paste immediately instead of silently truncating."""
        if input_id == "alias-name":
            self._show_form_error(
                f"[Lỗi]: {MULTILINE_NAME_ERROR_MESSAGE}",
                focus_id="alias-name",
            )
            return
        self._show_form_error(
            f"[Lỗi]: {MULTILINE_COMMAND_ERROR_MESSAGE}",
            focus_id="alias-command",
        )

    def _read_form_values(self) -> tuple[str, str, str]:
        alias_name = self.query_one("#alias-name", Input).value
        command = self.query_one("#alias-command", Input).value
        raw_description = self.query_one("#alias-description", Input).value
        return alias_name, command, raw_description

    @staticmethod
    def _normalize_description(raw_description: str) -> str | None:
        return raw_description if raw_description.strip() else None

    def _persist_alias(
        self,
        alias_name: str,
        command: str,
        raw_description: str,
        *,
        overwrite: bool = False,
        confirmation: AliasConfirmation | None = None,
        expected_source: CommandAlias | None = None,
    ) -> CommandAlias:
        if self._existing is None:
            return self._alias_service.create_alias(
                alias_name,
                command,
                description=self._normalize_description(raw_description),
                overwrite=overwrite,
                confirmation=confirmation,
            )

        base = expected_source if expected_source is not None else self._existing
        alias_name_arg = alias_name if alias_name != base.alias_name else None
        command_arg = command if command != base.command else None
        base_raw_desc = "" if base.description is None else base.description
        if raw_description != base_raw_desc:
            return self._alias_service.update_alias(
                self._existing.alias_id,
                alias_name=alias_name_arg,
                command=command_arg,
                description=self._normalize_description(raw_description),
                overwrite=overwrite,
                confirmation=confirmation,
                expected_source=base,
            )
        return self._alias_service.update_alias(
            self._existing.alias_id,
            alias_name=alias_name_arg,
            command=command_arg,
            overwrite=overwrite,
            confirmation=confirmation,
            expected_source=base,
        )

    def _submit_form(self) -> None:
        self._clear_form_error()
        alias_name, command, description = self._read_form_values()
        if "\n" in alias_name or "\r" in alias_name:
            self._show_form_error(
                f"[Lỗi]: {MULTILINE_NAME_ERROR_MESSAGE}",
                focus_id="alias-name",
            )
            return
        if "\n" in command or "\r" in command:
            self._show_form_error(
                f"[Lỗi]: {MULTILINE_COMMAND_ERROR_MESSAGE}",
                focus_id="alias-command",
            )
            return

        try:
            saved = self._persist_alias(alias_name, command, description)
        except AliasValidationError as exc:
            focus_id = (
                "alias-name" if exc.code in _NAME_ERROR_CODES else "alias-command"
            )
            self._show_form_error(f"[Lỗi]: {exc}", focus_id=focus_id)
            return
        except AliasAlreadyExistsError as exc:
            self._prompt_overwrite(
                alias_name=alias_name,
                command=command,
                description=description,
                confirmation=exc.confirmation,
            )
            return
        except AliasConfirmationStaleError as exc:
            self._prompt_source_changed(
                alias_name=alias_name,
                command=command,
                description=description,
                stale_error=exc,
            )
            return
        except AliasNotFoundError as exc:
            self._show_form_error(f"[Lỗi]: {exc}")
            return
        except StorageError as exc:
            self._show_form_error(
                f"[Lỗi]: {format_alias_storage_error(exc, saving=True)}"
            )
            return

        self.dismiss(saved)

    def _prompt_source_changed(
        self,
        *,
        alias_name: str,
        command: str,
        description: str,
        stale_error: AliasConfirmationStaleError,
    ) -> None:
        if self._existing is None:
            self._show_form_error(
                f"[Cảnh báo]: {stale_error}",
                style="yellow",
                focus_id="alias-name",
            )
            return

        try:
            aliases = self._alias_service.list_aliases()
        except StorageError as exc:
            self._show_form_error(f"[Lỗi]: {format_alias_storage_error(exc)}")
            return

        fresh_source = next(
            (alias for alias in aliases if alias.alias_id == self._existing.alias_id),
            None,
        )
        if fresh_source is None:
            self._show_form_error(
                f"[Lỗi]: Alias '{self._existing.alias_name}' không còn trên đĩa."
            )
            return

        detail = Text()
        detail.append("Bản lúc mở form : ")
        detail.append(
            f"{self._existing.alias_name} -> {self._existing.command}\n",
            style="dim",
        )
        detail.append("Bản trên đĩa    : ")
        detail.append(
            f"{fresh_source.alias_name} -> {fresh_source.command}\n",
            style="yellow",
        )
        if fresh_source.description != self._existing.description:
            old_desc = self._existing.description or "(không có)"
            new_desc = fresh_source.description or "(không có)"
            detail.append(
                f"Mô tả trên đĩa  : {old_desc} -> {new_desc}\n", style="yellow"
            )
        detail.append("Nội dung sẽ lưu : ")
        detail.append(f"{alias_name} -> {command}", style="green")

        def handle_confirm(confirmed: bool | None) -> None:
            self._on_source_change_confirmed(
                bool(confirmed),
                fresh_source=fresh_source,
                alias_name=alias_name,
                command=command,
                description=description,
            )

        self.app.push_screen(
            AliasConfirmScreen(
                title="Xác nhận ghi đè thay đổi ngoài phiên",
                message=(
                    f"Alias '{fresh_source.alias_name}' đã bị thay đổi từ phiên khác. "
                    "Bạn có muốn ghi đè bằng nội dung hiện tại trong form không?"
                ),
                detail=detail,
                confirm_label="Ghi đè (Y)",
                cancel_label="Hủy (N)",
            ),
            handle_confirm,
        )

    def _on_source_change_confirmed(
        self,
        confirmed: bool,
        *,
        fresh_source: CommandAlias,
        alias_name: str,
        command: str,
        description: str,
    ) -> None:
        if not confirmed:
            self._show_form_error(
                "Đã hủy lưu do alias nguồn đã đổi ngoài phiên. "
                "Kiểm tra lại hoặc nhấn Esc để hủy.",
                style="yellow",
                focus_id="alias-name",
            )
            return

        try:
            saved = self._persist_alias(
                alias_name,
                command,
                description,
                expected_source=fresh_source,
            )
        except AliasAlreadyExistsError as exc:
            self._existing = fresh_source
            self._prompt_overwrite(
                alias_name=alias_name,
                command=command,
                description=description,
                confirmation=exc.confirmation,
            )
            return
        except AliasConfirmationStaleError as exc:
            current_info = self._describe_current_state(alias_name)
            self._show_form_error(
                f"[Cảnh báo]: {exc}\n{current_info}\n"
                "Nhấn Enter để kiểm tra và xác nhận lại.",
                style="yellow",
                focus_id="alias-name",
            )
            return
        except AliasValidationError as exc:
            focus_id = (
                "alias-name" if exc.code in _NAME_ERROR_CODES else "alias-command"
            )
            self._show_form_error(f"[Lỗi]: {exc}", focus_id=focus_id)
            return
        except AliasNotFoundError as exc:
            self._show_form_error(f"[Lỗi]: {exc}")
            return
        except StorageError as exc:
            self._show_form_error(
                f"[Lỗi]: {format_alias_storage_error(exc, saving=True)}"
            )
            return

        self.dismiss(saved)

    def _prompt_overwrite(
        self,
        *,
        alias_name: str,
        command: str,
        description: str,
        confirmation: AliasConfirmation,
    ) -> None:
        detail = Text()
        detail.append(f"Alias     : {alias_name}\n", style="bold cyan")
        if confirmation.target_snapshot is not None:
            detail.append("Lệnh cũ   : ")
            detail.append(f"{confirmation.target_snapshot.command}\n", style="yellow")
        detail.append("Lệnh mới  : ")
        detail.append(command, style="green")

        def handle_confirm(confirmed: bool | None) -> None:
            self._on_overwrite_confirmed(
                bool(confirmed),
                alias_name=alias_name,
                command=command,
                description=description,
                confirmation=confirmation,
            )

        self.app.push_screen(
            AliasConfirmScreen(
                title="Xác nhận ghi đè alias",
                message=OVERWRITE_CONFIRM_MESSAGE,
                detail=detail,
                confirm_label="Ghi đè (Y)",
                cancel_label="Hủy (N)",
            ),
            handle_confirm,
        )

    def _describe_current_state(self, alias_name: str) -> str:
        try:
            aliases = self._alias_service.list_aliases()
        except StorageError as exc:
            return format_alias_storage_error(exc)

        parts: list[str] = []
        current_target = next(
            (alias for alias in aliases if alias.alias_name == alias_name),
            None,
        )
        if current_target is None:
            parts.append(f"Alias '{alias_name}' hiện không còn trên đĩa.")
        else:
            parts.append(
                f"Phiên bản hiện tại của '{alias_name}': {current_target.command}"
            )
        if self._existing is not None:
            current_source = next(
                (
                    alias
                    for alias in aliases
                    if alias.alias_id == self._existing.alias_id
                ),
                None,
            )
            if current_source is None:
                parts.append(
                    f"Alias nguồn '{self._existing.alias_name}' không còn tồn tại."
                )
            elif current_source != self._existing:
                parts.append(
                    f"Alias nguồn hiện tại ('{current_source.alias_name}'): "
                    f"{current_source.command}"
                )
        return "\n".join(parts)

    def _on_overwrite_confirmed(
        self,
        confirmed: bool,
        *,
        alias_name: str,
        command: str,
        description: str,
        confirmation: AliasConfirmation,
    ) -> None:
        if not confirmed:
            self._show_form_error(
                "Đã hủy ghi đè. Hãy đổi tên alias khác hoặc nhấn Esc để hủy.",
                style="yellow",
                focus_id="alias-name",
            )
            return

        try:
            saved = self._persist_alias(
                alias_name,
                command,
                description,
                overwrite=True,
                confirmation=confirmation,
            )
        except AliasConfirmationStaleError as exc:
            current_info = self._describe_current_state(alias_name)
            self._show_form_error(
                f"[Cảnh báo]: {exc}\n{current_info}\n"
                "Nhấn Enter để kiểm tra và xác nhận lại.",
                style="yellow",
                focus_id="alias-name",
            )
            return
        except AliasValidationError as exc:
            focus_id = (
                "alias-name" if exc.code in _NAME_ERROR_CODES else "alias-command"
            )
            self._show_form_error(f"[Lỗi]: {exc}", focus_id=focus_id)
            return
        except AliasNotFoundError as exc:
            self._show_form_error(f"[Lỗi]: {exc}")
            return
        except StorageError as exc:
            self._show_form_error(
                f"[Lỗi]: {format_alias_storage_error(exc, saving=True)}"
            )
            return

        self.dismiss(saved)


class _AliasOptionList(OptionList):
    """Alias list supporting Enter to reload and Esc to close cleanly."""

    async def _on_key(self, event: events.Key) -> None:
        screen = self.screen
        if not isinstance(screen, AliasScreen):
            await super()._on_key(event)
            return

        if event.key == "enter":
            event.stop()
            event.prevent_default()
            screen.select_highlighted_alias()
            return

        if event.key == "escape":
            event.stop()
            event.prevent_default()
            screen.dismiss(None)
            return

        await super()._on_key(event)


class AliasScreen(ModalScreen[CommandAlias | None]):
    """Dedicated screen for browsing, managing (CRUD), and reloading aliases."""

    DEFAULT_CSS = """
    AliasScreen {
        align: center middle;
    }

    #alias-container {
        width: 100%;
        height: 100%;
        padding: 1 2;
        background: $surface;
    }

    #alias-header {
        height: auto;
        margin-bottom: 1;
        text-style: bold;
    }

    #alias-status {
        height: auto;
        margin-bottom: 1;
        display: none;
    }

    #alias-list {
        height: 1fr;
        min-height: 6;
        margin-bottom: 1;
    }

    #alias-detail-scroll {
        height: 1fr;
        min-height: 6;
        border: round $primary;
        padding: 0 1;
        margin-bottom: 1;
    }

    #alias-detail {
        width: 100%;
        height: auto;
    }

    #alias-hint {
        height: auto;
        color: $text-muted;
    }
    """

    BINDINGS = [
        Binding("escape", "close_aliases", "Quay lại", show=False),
        Binding("n,N", "new_alias", "Tạo mới", show=False),
        Binding("e,E", "edit_alias", "Sửa", show=False),
        Binding("d,D", "delete_alias", "Xóa", show=False),
        Binding(
            "pageup",
            "scroll_detail_up",
            "Cuộn chi tiết lên",
            show=False,
            priority=True,
        ),
        Binding(
            "pagedown",
            "scroll_detail_down",
            "Cuộn chi tiết xuống",
            show=False,
            priority=True,
        ),
    ]

    def __init__(self, alias_service: AliasService) -> None:
        super().__init__()
        self._alias_service = alias_service
        self._aliases: list[CommandAlias] = []
        self._aliases_by_id: dict[str, CommandAlias] = {}
        self._load_failed = False

    def compose(self) -> ComposeResult:
        with Vertical(id="alias-container"):
            yield Static("=== QUẢN LÝ ALIAS ===", id="alias-header")
            yield Static("", id="alias-status", markup=True)
            yield _AliasOptionList(id="alias-list")
            detail_scroll = VerticalScroll(id="alias-detail-scroll")
            detail_scroll.can_focus = False
            with detail_scroll:
                yield Static("", id="alias-detail", markup=True)
            yield Static(_ALIAS_HINT, id="alias-hint", markup=False)

    def on_mount(self) -> None:
        self._reload_aliases()

    def action_close_aliases(self) -> None:
        self.dismiss(None)

    def action_scroll_detail_up(self) -> None:
        self.query_one("#alias-detail-scroll", VerticalScroll).scroll_page_up(
            animate=False
        )

    def action_scroll_detail_down(self) -> None:
        self.query_one("#alias-detail-scroll", VerticalScroll).scroll_page_down(
            animate=False
        )

    def action_new_alias(self) -> None:
        if self._load_failed and not self._reload_aliases():
            return
        self._open_form(existing=None)

    def action_edit_alias(self) -> None:
        alias_id = self._highlighted_alias_id()
        if alias_id is None:
            return
        fresh = self._fetch_fresh_alias(alias_id)
        if fresh is None:
            return
        self._open_form(existing=fresh)

    def action_delete_alias(self) -> None:
        alias_id = self._highlighted_alias_id()
        if alias_id is None:
            return
        fresh = self._fetch_fresh_alias(alias_id)
        if fresh is None:
            return

        detail = Text()
        detail.append("Alias   : ")
        detail.append(f"{fresh.alias_name}\n", style="bold cyan")
        detail.append("Câu lệnh: ")
        detail.append(fresh.command, style="green")
        if fresh.description:
            detail.append(f"\nMô tả   : {fresh.description}", style="dim")

        def handle_delete(confirmed: bool | None) -> None:
            self._on_delete_confirmed(bool(confirmed), fresh)

        self.app.push_screen(
            AliasConfirmScreen(
                title="Xác nhận xóa alias",
                message=f"Bạn có chắc muốn xóa alias '{fresh.alias_name}'?",
                detail=detail,
                confirm_label="Xóa alias (Y)",
                cancel_label="Hủy (N)",
            ),
            handle_delete,
        )

    def select_highlighted_alias(self) -> None:
        alias_id = self._highlighted_alias_id()
        if alias_id is None:
            return
        self._reload_and_dismiss(alias_id)

    def on_option_list_option_highlighted(
        self,
        event: OptionList.OptionHighlighted,
    ) -> None:
        if event.option_list.id != "alias-list" or event.option.id is None:
            return
        event.stop()
        alias = self._aliases_by_id.get(str(event.option.id))
        if alias is not None:
            self._display_alias_detail(alias)

    def on_option_list_option_selected(
        self,
        event: OptionList.OptionSelected,
    ) -> None:
        if event.option_list.id != "alias-list" or event.option.id is None:
            return
        event.stop()
        self._reload_and_dismiss(str(event.option.id))

    def _highlighted_alias_id(self) -> str | None:
        option_list = self.query_one("#alias-list", OptionList)
        if (
            not option_list.display
            or option_list.option_count == 0
            or option_list.highlighted is None
        ):
            return None
        option = option_list.get_option_at_index(option_list.highlighted)
        return str(option.id) if option.id is not None else None

    def _open_form(self, *, existing: CommandAlias | None) -> None:
        is_edit = existing is not None
        prior_id = (
            existing.alias_id if existing is not None else self._highlighted_alias_id()
        )

        def handle_form_closed(saved: CommandAlias | None) -> None:
            self._on_form_closed(
                saved,
                is_edit=is_edit,
                prior_id=prior_id,
            )

        self.app.push_screen(
            AliasFormScreen(self._alias_service, existing=existing),
            handle_form_closed,
        )

    def _on_form_closed(
        self,
        saved: CommandAlias | None,
        *,
        is_edit: bool,
        prior_id: str | None,
    ) -> None:
        if saved is not None:
            message = ALIAS_UPDATED_MESSAGE if is_edit else ALIAS_CREATED_MESSAGE
            self._reload_aliases(
                select_id=saved.alias_id,
                status_message=message,
                status_style="green",
            )
            return
        self._reload_aliases(select_id=prior_id)

    def _on_delete_confirmed(self, confirmed: bool, target: CommandAlias) -> None:
        if not confirmed:
            self._focus_list_if_visible()
            return
        try:
            self._alias_service.delete_alias(
                target.alias_id,
                expected_snapshot=target,
            )
        except AliasConfirmationStaleError:
            self._reload_aliases(
                select_id=target.alias_id,
                status_message=DELETE_STALE_ALIAS_MESSAGE,
                status_style="yellow",
            )
            return
        except AliasNotFoundError:
            self._handle_missing_alias()
            return
        except StorageError as exc:
            self._show_storage_error(exc, saving=True)
            return

        self._reload_aliases(
            status_message=ALIAS_DELETED_MESSAGE,
            status_style="green",
        )

    def _fetch_fresh_alias_with_list(
        self,
        alias_id: str,
    ) -> tuple[CommandAlias, list[CommandAlias]] | None:
        try:
            aliases = self._alias_service.list_aliases()
        except StorageError as exc:
            self._show_storage_error(exc)
            return None

        fresh = next(
            (alias for alias in aliases if alias.alias_id == alias_id),
            None,
        )
        if fresh is None:
            self._handle_missing_alias(preloaded=aliases)
            return None
        return fresh, aliases

    def _fetch_fresh_alias(self, alias_id: str) -> CommandAlias | None:
        result = self._fetch_fresh_alias_with_list(alias_id)
        return result[0] if result is not None else None

    def _reload_and_dismiss(self, alias_id: str) -> None:
        displayed = self._aliases_by_id.get(alias_id)
        result = self._fetch_fresh_alias_with_list(alias_id)
        if result is None:
            return
        fresh, aliases = result
        if displayed is not None and (
            fresh.alias_name != displayed.alias_name
            or fresh.command != displayed.command
        ):
            self._apply_aliases(
                aliases,
                select_id=fresh.alias_id,
                status_message=CHANGED_ALIAS_MESSAGE,
                status_style="yellow",
            )
            return
        self.dismiss(fresh)

    def _handle_missing_alias(
        self,
        *,
        preloaded: list[CommandAlias] | None = None,
    ) -> None:
        if preloaded is None:
            if not self._reload_aliases():
                return
        else:
            self._apply_aliases(preloaded)
        status = self.query_one("#alias-status", Static)
        if not self._aliases:
            status.update(
                Text(f"{MISSING_ALIAS_MESSAGE} {EMPTY_ALIASES_MESSAGE}", style="yellow")
            )
        else:
            status.update(Text(MISSING_ALIAS_MESSAGE, style="yellow"))
        status.display = True

    def _show_storage_error(self, exc: StorageError, *, saving: bool = False) -> None:
        self._load_failed = not saving
        if not saving:
            self._aliases = []
            self._aliases_by_id = {}
            option_list = self.query_one("#alias-list", OptionList)
            option_list.clear_options()
            option_list.display = False
            self.query_one("#alias-detail", Static).update(
                Text("Nhấn Esc để quay lại màn hình chính.", style="dim")
            )

        status = self.query_one("#alias-status", Static)
        status.update(
            Text(
                f"[Lỗi]: {format_alias_storage_error(exc, saving=saving)}",
                style="red",
            )
        )
        status.display = True
        if saving:
            self._focus_list_if_visible()

    def _display_alias_detail(self, alias: CommandAlias) -> None:
        detail_widget = self.query_one("#alias-detail", Static)
        detail_widget.update(format_alias_detail(alias))
        self.query_one("#alias-detail-scroll", VerticalScroll).scroll_home(
            animate=False
        )

    def _focus_list_if_visible(self) -> None:
        option_list = self.query_one("#alias-list", OptionList)
        if self._aliases and option_list.display:
            option_list.focus()

    def _apply_aliases(
        self,
        aliases: list[CommandAlias],
        *,
        select_id: str | None = None,
        status_message: str | None = None,
        status_style: str = "green",
    ) -> None:
        self._load_failed = False
        self._aliases = list(aliases)
        self._aliases_by_id = {alias.alias_id: alias for alias in self._aliases}

        option_list = self.query_one("#alias-list", OptionList)
        status = self.query_one("#alias-status", Static)
        detail = self.query_one("#alias-detail", Static)

        option_list.clear_options()
        if not self._aliases:
            option_list.display = False
            if status_message:
                status.update(
                    Text(
                        f"{status_message} {EMPTY_ALIASES_MESSAGE}",
                        style=status_style,
                    )
                )
            else:
                status.update(Text(EMPTY_ALIASES_MESSAGE, style="yellow"))
            status.display = True
            detail.update(Text(""))
            return

        option_list.display = True
        option_list.add_options(
            [
                Option(format_alias_row(alias), id=alias.alias_id)
                for alias in self._aliases
            ]
        )

        selected_index = 0
        if select_id is not None:
            for idx, alias in enumerate(self._aliases):
                if alias.alias_id == select_id:
                    selected_index = idx
                    break
        option_list.highlighted = selected_index
        self._display_alias_detail(self._aliases[selected_index])
        option_list.focus()

        if status_message:
            status.update(Text(status_message, style=status_style))
            status.display = True
        else:
            status.display = False

    def _reload_aliases(
        self,
        *,
        select_id: str | None = None,
        status_message: str | None = None,
        status_style: str = "green",
    ) -> bool:
        try:
            aliases = self._alias_service.list_aliases()
        except StorageError as exc:
            self._show_storage_error(exc)
            return False

        self._apply_aliases(
            aliases,
            select_id=select_id,
            status_message=status_message,
            status_style=status_style,
        )
        return True
