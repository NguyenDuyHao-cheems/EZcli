"""Keyboard-first History screen for UC02 (list, fuzzy search, detail, reload)."""

from __future__ import annotations

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from ezcli.domain.models import SafetyLevel
from ezcli.storage import HistoryRecord, HistoryService, StorageError

EMPTY_HISTORY_MESSAGE = "Chưa có lịch sử thao tác nào được ghi nhận."
NO_MATCH_HISTORY_MESSAGE = "Không tìm thấy bản ghi lịch sử phù hợp."
MISSING_HISTORY_MESSAGE = (
    "Bản ghi lịch sử đã chọn không còn tồn tại; danh sách đã được làm mới."
)
_HISTORY_HINT = (
    "[↑/↓] Chọn | [Tab] Đổi lọc/danh sách | [Enter] Nạp lại lệnh | "
    "[PgUp/PgDn] Cuộn chi tiết | [Esc] Quay lại"
)


def _safety_color(level: SafetyLevel) -> str:
    if level == SafetyLevel.SAFE:
        return "green"
    if level == SafetyLevel.WARNING:
        return "yellow"
    return "red"


def format_history_row(record: HistoryRecord) -> Text:
    """Format one history list row with all PA04 TC-05 summary fields."""
    timestamp_text = record.timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    safety_label = record.safety_level.value.upper()
    safety_color = _safety_color(record.safety_level)
    exit_text = "-" if record.exit_code is None else str(record.exit_code)

    summary_prompt = " ".join(record.prompt.split())

    row = Text()
    row.append(f"{timestamp_text} | ", style="dim")
    row.append(f"Status: {record.status.value}")
    row.append(" | Safety: ")
    row.append(f"[{safety_label}]", style=f"bold {safety_color}")
    row.append(f" | Exit Code: {exit_text}\n")
    row.append(f"  Prompt : {summary_prompt}\n")
    row.append("  Command: ")
    row.append(record.command, style=safety_color)
    return row


def format_history_detail(record: HistoryRecord) -> Text:
    """Format full execution detail for the selected history record."""
    timestamp_text = record.timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    safety_label = record.safety_level.value.upper()
    safety_color = _safety_color(record.safety_level)
    exit_text = "N/A" if record.exit_code is None else str(record.exit_code)
    cwd_text = record.context.working_directory or "-"

    detail = Text()
    detail.append("Chi tiết bản ghi\n", style="bold")
    detail.append(f"Thời gian : {timestamp_text}\n")
    detail.append(f"Trạng thái: {record.status.value} | Mức an toàn: ")
    detail.append(f"[{safety_label}]", style=f"bold {safety_color}")
    detail.append(f" | Mã thoát: {exit_text}")
    if record.execution_duration_ms is not None:
        detail.append(f" | Thời lượng: {record.execution_duration_ms} ms")
    detail.append(f"\nThư mục   : {cwd_text}\n")
    detail.append(f"Yêu cầu   : {record.prompt}\n")
    detail.append("Câu lệnh  : ")
    detail.append(f"{record.command}\n", style=safety_color)

    if record.matched_rules:
        detail.append("Quy tắc khớp:\n", style=f"bold {safety_color}")
        for match in record.matched_rules:
            detail.append(
                f"- {match.matched_text} ({match.rule_id})\n",
                style=safety_color,
            )

    if record.explanation:
        detail.append("Giải thích:\n", style="bold")
        detail.append(f"{record.explanation}\n")

    if record.stdout is None and record.stderr is None:
        detail.append("\nChưa thực thi (không có stdout/stderr).", style="dim")
        return detail

    if record.stdout is not None:
        detail.append("\nStdout:\n", style="bold")
        if record.stdout:
            detail.append(record.stdout)
            if not record.stdout.endswith("\n"):
                detail.append("\n")
        else:
            detail.append("(trống)\n", style="dim")

    if record.stderr is not None:
        detail.append("Stderr:\n", style="bold")
        if record.stderr:
            detail.append(record.stderr, style="red")
        else:
            detail.append("(trống)", style="dim")

    return detail


class _HistoryFilterInput(Input):
    """Filter box that jumps straight to the list on Down."""

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "down":
            screen = self.screen
            if isinstance(screen, HistoryScreen) and screen.focus_history_list():
                event.stop()
                event.prevent_default()
                return
        await super()._on_key(event)


class _HistoryOptionList(OptionList):
    """History list supporting Enter to reload and Up at row 0 back to filter."""

    async def _on_key(self, event: events.Key) -> None:
        screen = self.screen
        if not isinstance(screen, HistoryScreen):
            await super()._on_key(event)
            return

        if event.key == "enter":
            event.stop()
            event.prevent_default()
            screen.select_highlighted_record()
            return

        if event.key == "up" and self.highlighted == 0:
            event.stop()
            event.prevent_default()
            screen.focus_filter_input()
            return

        if event.key == "escape":
            event.stop()
            event.prevent_default()
            screen.dismiss(None)
            return

        await super()._on_key(event)


class HistoryScreen(ModalScreen[HistoryRecord | None]):
    """Dedicated screen for browsing, fuzzy-searching, and reloading history."""

    DEFAULT_CSS = """
    HistoryScreen {
        align: center middle;
    }

    #history-container {
        width: 100%;
        height: 100%;
        padding: 1 2;
        background: $surface;
    }

    #history-header {
        height: auto;
        margin-bottom: 1;
        text-style: bold;
    }

    #history-filter {
        margin-bottom: 1;
    }

    #history-status {
        height: auto;
        margin-bottom: 1;
        display: none;
    }

    #history-list {
        height: 1fr;
        min-height: 6;
        margin-bottom: 1;
    }

    #history-detail-scroll {
        height: 1fr;
        min-height: 6;
        border: round $primary;
        padding: 0 1;
        margin-bottom: 1;
    }

    #history-detail {
        width: 100%;
        height: auto;
    }

    #history-hint {
        height: auto;
        color: $text-muted;
    }
    """

    BINDINGS = [
        Binding("escape", "close_history", "Quay lại", show=False),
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

    def __init__(self, history_service: HistoryService) -> None:
        super().__init__()
        self._history_service = history_service
        self._records: list[HistoryRecord] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="history-container"):
            yield Static("=== LỊCH SỬ THAO TÁC ===", id="history-header")
            yield _HistoryFilterInput(
                placeholder="Lọc mờ theo yêu cầu hoặc câu lệnh...",
                id="history-filter",
            )
            yield Static("", id="history-status", markup=True)
            yield _HistoryOptionList(id="history-list")
            detail_scroll = VerticalScroll(id="history-detail-scroll")
            detail_scroll.can_focus = False
            with detail_scroll:
                yield Static("", id="history-detail", markup=True)
            yield Static(_HISTORY_HINT, id="history-hint", markup=False)

    def on_mount(self) -> None:
        self._refresh_entries("")
        self.focus_filter_input()

    def action_close_history(self) -> None:
        self.dismiss(None)

    def action_scroll_detail_up(self) -> None:
        self.query_one("#history-detail-scroll", VerticalScroll).scroll_page_up(
            animate=False
        )

    def action_scroll_detail_down(self) -> None:
        self.query_one("#history-detail-scroll", VerticalScroll).scroll_page_down(
            animate=False
        )

    def focus_filter_input(self) -> None:
        filter_input = self.query_one("#history-filter", Input)
        if not filter_input.disabled:
            filter_input.focus()

    def focus_history_list(self) -> bool:
        option_list = self.query_one("#history-list", OptionList)
        if not self._records or not option_list.display:
            return False
        if option_list.highlighted is None:
            option_list.highlighted = 0
        option_list.focus()
        return True

    def select_highlighted_record(self) -> None:
        option_list = self.query_one("#history-list", OptionList)
        if (
            not option_list.display
            or option_list.option_count == 0
            or option_list.highlighted is None
        ):
            return
        option = option_list.get_option_at_index(option_list.highlighted)
        if option.id is None:
            return
        record = self._lookup_record(str(option.id))
        if record is not None:
            self.dismiss(record)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "history-filter":
            return
        event.stop()
        self._refresh_entries(event.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "history-filter":
            return
        event.stop()
        self.focus_history_list()

    def on_option_list_option_highlighted(
        self,
        event: OptionList.OptionHighlighted,
    ) -> None:
        if event.option_list.id != "history-list" or event.option.id is None:
            return
        event.stop()
        self._show_detail_for_id(str(event.option.id))

    def on_option_list_option_selected(
        self,
        event: OptionList.OptionSelected,
    ) -> None:
        if event.option_list.id != "history-list" or event.option.id is None:
            return
        event.stop()
        record = self._lookup_record(str(event.option.id))
        if record is not None:
            self.dismiss(record)

    def _lookup_record(self, history_id: str) -> HistoryRecord | None:
        try:
            record = self._history_service.get_entry(history_id)
        except StorageError as exc:
            self._show_storage_error(exc)
            return None
        if record is None:
            self._handle_missing_record()
            return None
        return record

    def _handle_missing_record(self) -> None:
        current_query = self.query_one("#history-filter", Input).value
        if not self._refresh_entries(current_query):
            return
        status = self.query_one("#history-status", Static)
        if not self._records:
            suffix = (
                NO_MATCH_HISTORY_MESSAGE
                if current_query.strip()
                else EMPTY_HISTORY_MESSAGE
            )
            status.update(Text(f"{MISSING_HISTORY_MESSAGE} {suffix}", style="yellow"))
            status.display = True
            self.focus_filter_input()
        else:
            status.update(Text(MISSING_HISTORY_MESSAGE, style="yellow"))
            status.display = True

    def _show_storage_error(self, exc: StorageError) -> None:
        self._records = []
        option_list = self.query_one("#history-list", OptionList)
        option_list.clear_options()
        option_list.display = False

        status = self.query_one("#history-status", Static)
        status.update(Text(f"[Lỗi]: Không thể đọc lịch sử ({exc}).", style="red"))
        status.display = True

        self.query_one("#history-detail", Static).update(
            Text("Nhấn Esc để quay lại màn hình chính.", style="dim")
        )
        self.focus_filter_input()

    def _display_record_detail(self, record: HistoryRecord) -> None:
        detail_widget = self.query_one("#history-detail", Static)
        detail_widget.update(format_history_detail(record))
        self.query_one("#history-detail-scroll", VerticalScroll).scroll_home(
            animate=False
        )

    def _show_detail_for_id(self, history_id: str) -> None:
        record = self._lookup_record(history_id)
        if record is None:
            return
        self._display_record_detail(record)

    def _refresh_entries(self, query: str) -> bool:
        try:
            records = (
                self._history_service.search_entries(query)
                if query.strip()
                else self._history_service.list_entries()
            )
        except StorageError as exc:
            self._show_storage_error(exc)
            return False

        self._records = list(records)

        option_list = self.query_one("#history-list", OptionList)
        status = self.query_one("#history-status", Static)
        detail = self.query_one("#history-detail", Static)

        option_list.clear_options()
        if not self._records:
            option_list.display = False
            message = (
                NO_MATCH_HISTORY_MESSAGE if query.strip() else EMPTY_HISTORY_MESSAGE
            )
            status.update(Text(message, style="yellow"))
            status.display = True
            detail.update(Text(""))
            return True

        status.display = False
        option_list.display = True
        option_list.add_options(
            [
                Option(format_history_row(record), id=record.history_id)
                for record in self._records
            ]
        )
        option_list.highlighted = 0
        self._display_record_detail(self._records[0])
        return True
