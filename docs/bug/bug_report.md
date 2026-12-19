# Bug register — EZcli

Baseline: audit tĩnh branch `dev`, 12/12/2026. Các lỗi dưới đây là phát hiện tại thời điểm audit, chưa tái kiểm tra trên HEAD hiện tại và chưa chạy ứng dụng/test. P0/P1 là mức ưu tiên đề xuất. BUG-13 là phát hiện CI bổ sung từ mục 9 của audit.

## Danh sách lỗi

| ID | Priority | Mô tả | Vị trí | PA liên quan | Task xử lý | Tiêu chí đóng lỗi | Status |
|---|---|---|---|---|---|---|---|
| BUG-01 | P0 | History ghi hai file | `src/ezcli/storage/history_store.py`, application/, tui/ | TC01/05/08 | HAO-04, HA-03 | Một HistoryStore; mỗi execution ghi đúng một bản ghi; /history đọc cùng nguồn | In progress (Storage đã có một nguồn `history.json`, nhưng `CommandService` và TUI vẫn ghi file cũ.) |
| BUG-02 | P0 | HistoryEntry sai schema PA03 | `src/ezcli/storage/history_mapping.py`, `src/ezcli/storage/history_store.py`, `tests/fixtures/storage/migration/history_legacy_v0_domain_entry.json`, domain/models.py, history/ | TC08 | HAO-01, HA-03, HAO-04 | Đủ trường và cấu trúc lồng nhau theo PA03; test serialization | Fixed (Schema PA03, mapping và serialization đã có test (test_storage_history_mapping.py).) |
| BUG-03 | P1 | Thiếu FIFO 1000 bản ghi | `src/ezcli/storage/history_store.py`, history/ | BR04 | HA-03 | Append bản ghi 1001 loại bản ghi cũ nhất | In progress (đã có `src/ezcli/storage/history_store.py` và `tests/test_storage_history_store.py`) |
| BUG-04 | P0 | Lỗi storage không được xử lý hoặc bị nuốt | `src/ezcli/storage/validation.py`, `src/ezcli/storage/config_store.py`, `src/ezcli/storage/history_store.py`, history/, tui/ | NFR07, TC08/09 | HA-02, HA-03, HAO-04 | Thông báo lỗi, bảo toàn dữ liệu, atomic write; test lỗi JSON/I/O | In progress (`validation`, `config_store`, `history_store` đã ném lỗi có kiểu và giữ file.) |
| BUG-05 | P0 | Gõ q trong prompt làm thoát app | tui/ | FR01 | DUONG-02 | Gõ q bình thường; phím thoát riêng; test keyboard | Verified (`uv run python -m pytest tests/unit/test_tui.py`, 41/41 PASS gồm `test_typing_q_in_prompt_does_not_exit_app`, `test_ctrl_q_exits_app`, `test_modify_screen_allows_typing_q_and_keeps_command_on_empty_edit`, nhánh `feat/duong-02-core-tui`, 19/12/2026) |
| BUG-06 | P1 | Safety rules hardcode, thiếu matched_rules | safety/ | PA03, TC08 | HANH-02 | Đọc safety_rules.json, lưu rule IDs, test phân loại | Open (static audit) |
| BUG-07 | P1 | Thiếu nhãn safety rõ ràng và vẫn hiện Execute khi blocked | tui/ | BR02, TC01/03 | DUONG-02 | Hiện nhãn/lý do; vô hiệu hóa Execute khi blocked | Verified (`uv run python -m pytest tests/unit/test_tui.py`, 41/41 PASS gồm `test_show_result_displays_warning_label_and_reasons`, `test_show_result_displays_blocked_command`, `test_blocked_command_denies_execute_and_modify_but_allows_describe`, `test_tui_plugin_remove_blocked_command_renders_label_and_locks_actions`, nhánh `feat/duong-02-core-tui`, 19/12/2026) |
| BUG-08 | P1 | Context thiếu trường và không giữ snapshot | context/, application/ | FR09, PA03, TC08 | HAO-03, HAO-04 | Context đầy đủ theo PA03, giữ snapshot xuyên suốt pipeline | Open (static audit) |
| BUG-09 | P1 | Thông báo lỗi Ollama chưa khớp tiếng Việt | llm/, tui/ | TC04 | DUONG-02, HAO-04 | Thông báo đúng đặc tả; giữ phiên và cho retry | In progress (TUI chuẩn hóa tiếng Việt PASS ở `test_handle_generation_error_updates_result_area`, `test_ollama_error_allows_retry_when_service_recovers`, `test_describe_action_shows_vietnamese_error_when_ollama_unavailable`, nhánh `feat/duong-02-core-tui`, 19/12/2026; chờ `HAO-04`) |
| BUG-10 | P1 | Sau execution không reset state; execution đồng bộ có thể khóa UI | tui/ | UC01 | DUONG-02 | Reset state, không chạy lại command cũ ngoài ý muốn; worker và test UI | Verified (`uv run python -m pytest tests/unit/test_tui.py`, 41/41 PASS gồm `test_keyboard_y_executes_in_worker_locks_keys_and_resets_state`, `test_execution_failed_displays_stderr_and_resets_state`, `test_stale_generation_callback_is_ignored_after_escape`, `test_stale_explanation_callback_is_ignored_after_escape`, nhánh `feat/duong-02-core-tui`, 19/12/2026) |
| BUG-11 | P1 | Rule chưa bao phủ ví dụ chmod 777 | safety/ | PA02 UC01 | HANH-02 | Fixture xác minh phân loại WARNING theo PA; không chạy lệnh thật | Open (static audit) |
| BUG-12 | P1 | Explanation không được lưu vào history | application/, tui/ | PA03, TC08 | HAO-04 | Giữ explanation trong pipeline và bản ghi JSON | Open (static audit) |
| BUG-13 | P1 | CI chỉ chạy với main, không chạy PR vào dev | .github/workflows/ci.yml | NFR08 | HAO-02 | Workflow kích hoạt push/PR dev và giữ quality gates | Open (static audit) |

## Ghi chú bằng chứng audit

- BUG-01: CommandService dùng `~/.local/share/ezcli/history.json`; TUI dùng `.ezcli_history.json` và gọi lưu riêng. Chốt đường dẫn theo PA phiên bản cuối trước khi sửa.
- BUG-02: HistoryEntry hiện có prompt, command, timestamp, safety, status, exit_code; đối chiếu đầy đủ schema PA03.
- BUG-03: HistoryStore append nhưng chưa thấy cắt FIFO.
- BUG-04: json.loads trực tiếp và TUI có except Exception: pass khi record_outcome.
- BUG-05: PromptTextArea._on_key và Binding q priority=True.
- BUG-06: _BLOCKED_PATTERNS và _WARNING_PATTERNS hardcode.
- BUG-07: phân loại qua màu, hướng dẫn Execute vẫn xuất hiện; handler có chặn.
- BUG-08: context hiện có current_directory, shell, operating_system.
- BUG-09: adapter báo lỗi kết nối bằng tiếng Anh; chuẩn hóa ở presentation.
- BUG-10: _on_confirmation chưa reset _prepared sau thực thi; gọi executor đồng bộ. Mức độ ảnh hưởng cần test runtime.
- BUG-11: rule chmod hiện tập trung vào tùy chọn đệ quy; cần xác minh bằng unit test.
- BUG-12: _show_explanation chỉ hiển thị, chưa chuyển explanation vào history.
- BUG-13: workflow on.push và on.pull_request chỉ có main.

## Theo dõi và đóng lỗi

Trước khi sửa, tái hiện hoặc xác minh trên HEAD; nếu không còn lỗi, ghi bằng chứng. Trạng thái: Open, In progress, Fixed (chưa xác minh), Verified, Cannot reproduce. Khi đóng lỗi ghi test command, kết quả thực tế, commit/PR và ngày. Cập nhật [matrix_check.md](matrix_check.md) trong cùng PR theo AGENTS.md. Task và owner theo [implement_plan.md](implement_plan.md). Không chạy lệnh nguy hiểm thật để tái hiện safety bugs.

Các chức năng chưa triển khai (alias, fuzzy search, config/plugin storage...) được theo dõi trong implementation plan và matrix, không đánh đồng với lỗi runtime. Coverage fail_under=0 là đề xuất cải thiện, không phải bug chức năng.
