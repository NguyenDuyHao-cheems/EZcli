# PA compliance matrix — EZcli

Baseline 12/12/2026, branch dev. Đây là baseline audit tĩnh, không phải kết quả nghiệm thu. HAO-01 dùng bốn tài liệu PA tại commit `9bfcb14` theo [baseline](implement_plan.md#3-baseline-và-contract-hao-01). Phiên bản chính thức ngoài repo chưa xác minh.

## Quy ước

- Missing: chưa thấy implementation; Partial: có một phần hoặc chưa đủ bằng chứng; Unverified: chưa xác minh; Implemented: code đầy đủ nhưng chưa nghiệm thu; Verified: test thực tế đạt và có bằng chứng; Blocked: có trở ngại ghi rõ.
- Evidence phải có path/symbol, test command hoặc test ID, kết quả thực tế, commit/PR và ngày kiểm tra. Không ghi PASS nếu chưa chạy. Tách test fail khỏi trạng thái implementation.
- Mỗi dòng có owner suy ra từ task ID trong [implement_plan.md](implement_plan.md). Cập nhật khi thay đổi code/test/PA, cùng PR. Khi regression, hạ trạng thái và ghi blocker.

## Matrix

| PA / ID | Tiêu chí | Status | Evidence hiện tại | Task | Verification | Kết quả / blocker | Updated |
|---|---|---|---|---|---|---|---|
| PA01 FR-01–03 | Nhập prompt, sinh và hiển thị Bash | Partial | `tui/`, `llm/`, [ui_contract.md](ui_contract.md) | DUONG-01, DUONG-02 | PA04 TC-01 | Thiết kế UI `DUONG-01` chờ nhóm chốt trên PR #17; code và PA04 TC-01 NOT RUN | 14/12/2026 |
| PA01 FR-04 / NFR-03–04; PA02 BR-01–02 | Safety và xác nhận | Partial | `execution.execute_command`, `tui.EZcliApp._on_confirmation`, [ui_contract.md](ui_contract.md) | HANH-02, HAO-03, HAO-04, DUONG-01, DUONG-02 | `tests/test_execution.py`, `test_edit_and_confirm_reuse_generation_directory` | PASS kiểm tra xác nhận/chặn tại executor và UI hủy; thiết kế khóa `E`/`M` khi `BLOCKED` và re-check khi nạp/sửa chờ chốt; PA04 TC-01/03 toàn luồng NOT RUN | 14/12/2026 |
| PA01 FR-05–06 | Thực thi và giải thích | Partial | `execution.execute_command`, `tui.EZcliApp._on_confirmation`, [ui_contract.md](ui_contract.md) | HAO-03, HAO-04, DUONG-01, DUONG-02 | `tests/test_execution.py`, `test_edit_and_confirm_reuse_generation_directory` | PASS chạy Bash trong cwd đã chụp; PA04 TC-01/02 toàn luồng NOT RUN | 14/12/2026 |
| PA01 FR-07; PA02 UC02/BR-04 | History, FIFO 1000 | Partial | `history/`, `tui/`, [ui_contract.md](ui_contract.md); hai file | HA-03, HA-04, DUONG-01, DUONG-03 | PA04 TC-05/08 | Thiết kế UI UC02 chờ chốt; kiểm thử NOT RUN | 14/12/2026 |
| PA01 FR-08; PA02 UC03/BR-05 | Alias CRUD, validation | Missing | Chưa thấy alias module; thiết kế UI ở [ui_contract.md](ui_contract.md) | HANH-03, HANH-04, DUONG-01, DUONG-04 | PA04 TC-07/09 | Thiết kế UI UC03 chờ chốt; chưa có code, NOT RUN | 14/12/2026 |
| PA01 FR-09 | Context hỗ trợ sinh command | Verified | `context.get_environment_context`, `application.CommandService.prepare_command` | HAO-03 | `tests/test_context.py`, `test_prepare_command_returns_safe_result` | PASS kiểm tra snapshot được truyền vào LLM mock | 13/12/2026 |
| PA01 FR-10 | Fuzzy history | Missing | `history/`, [ui_contract.md](ui_contract.md) | HA-04, DUONG-01, DUONG-03 | PA04 TC-06 | Thiết kế UI lọc mờ chờ chốt; chưa có code, NOT RUN | 14/12/2026 |
| PA01 FR-11 | Knowledge lookup | Unverified | plugins/ chỉ quản lý cài đặt | HAO-05 (stretch) |  | NOT RUN | 12/12/2026 |
| PA01 NFR-01 | Latency mục tiêu ≤1s | Unverified | Chưa benchmark | HAO-05 | Benchmark | NOT RUN | 12/12/2026 |
| PA01 NFR-02; PA02 BR-03 | Local processing/data | Partial | llm/ local mặc định | HAO-04 | Local integration | NOT RUN | 12/12/2026 |
| PA01 NFR-05 | Linux/Bash | Partial | `execution.execute_command` | HAO-03 | `test_bash_smoke_in_requested_directory`, `test_missing_working_directory_does_not_run_bash_elsewhere` | PASS trên Linux/Bash; full suite chưa hoàn tất | 13/12/2026 |
| PA01 NFR-06–07 | JSON, xử lý lỗi | Partial | `history/`, [ui_contract.md](ui_contract.md); lỗi bị nuốt | HA-02, HAO-04, DUONG-01, DUONG-02 | PA04 TC-04/08/09 | Thiết kế trả `ExecutionOutcome` và báo lỗi storage chờ chốt; kiểm thử NOT RUN | 14/12/2026 |
| PA01 NFR-08 | Maintainability | Partial | `tests/`, `pyproject.toml` | HAO-05 | Ruff, mypy, pytest, build thủ công | Ruff, mypy, build PASS; pytest còn lỗi baseline bên dưới | 13/12/2026 |
| PA02 UC01 | Sinh, xác nhận, thực thi | Partial | `application.CommandService.prepare_command`, `tui.EZcliApp._on_confirmation`, `execution.execute_command`, [ui_contract.md](ui_contract.md) | HAO-03, HAO-04, DUONG-01, DUONG-02 | `test_edit_and_confirm_reuse_generation_directory` | PASS kiểm tra giữ context từ sinh lệnh qua sửa và xác nhận; khác biệt hủy ở `ConfirmScreen` chờ chốt; PA04 TC-01–04/10 toàn luồng NOT RUN | 14/12/2026 |
| PA02 §5.2 | Màn hình gợi ý lệnh hệ thống: gõ `/` hiện menu lệnh kèm mô tả | Verified | `tui.CommandOptionList`, `tui.PromptTextArea._on_key`, `tui.EZcliApp.on_text_area_changed`, `on_command_selected`, `tui.commands.SLASH_COMMANDS`  | PR #16 | `test_enter_submits_typed_command_not_menu`, `test_down_enter_fills_without_submit`, `test_escape_closes_menu_from_prompt`, `test_abort_action_resets_prepared_command`, `test_show_result_displays_shell_style_directory` | PASS 3/3 test bàn phím | 15/12/2026 |
| PA03 SystemConfig | config.json | Missing | Chưa thấy store | HA-02 | Config tests | NOT RUN | 13/12/2026 |
| PA03 EnvironmentContext | Context schema | Verified | `domain.models.EnvironmentContext.to_dict`, `context.get_environment_context` | HAO-01, HAO-03 | `tests/test_context.py`, `test_edit_and_confirm_reuse_generation_directory` | PASS đủ 6 trường, nhánh tùy chọn, snapshot xuyên suốt; lưu lịch sử theo hàng TC-08 | 13/12/2026 |
| PA03 HistoryEntry | History schema, stdout/stderr/duration | Partial | `domain.models.HistoryEntry`; contract PA03 trong implementation plan | HAO-01, HA-03, HAO-04 | PA04 TC-08 | NOT RUN serialize/migration và đọc lại | 13/12/2026 |
| PA03 HistoryEntry.execution_duration_ms | Thời lượng ở kết quả thực thi | Verified | `domain.models.ExecutionResult`, `execution.execute_command` | HAO-03 | `tests/test_execution.py` | PASS success, nonzero, timeout, lỗi khởi chạy và không có thời lượng khi không chạy; lưu JSON theo hàng TC-08 | 13/12/2026 |
| PA03 SafetyRule/HistoryRuleMatch | Rules JSON, matched_rules | Missing | safety/ hardcode | HANH-02 | TC-03/08 | NOT RUN | 12/12/2026 |
| PA03 CommandAlias | aliases.json | Missing | Chưa thấy store | HANH-03 | TC-07/09 | NOT RUN | 12/12/2026 |
| PA03 Plugin | Plugin catalog persistence | Partial | plugins/ hardcode | HAO-05 (stretch) | Plugin tests | NOT RUN | 12/12/2026 |
| PA04 TC-01 | Safe execution | Partial | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) | DUONG-05 | PA04 TC-01 | NOT RUN | 14/12/2026 |
| PA04 TC-02 | Explain/cancel | Partial | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) (kèm tiêu chí riêng hủy tại `ConfirmScreen`) | DUONG-05 | PA04 TC-02 | NOT RUN | 14/12/2026 |
| PA04 TC-03 | Blocked command | Partial | Audit tĩnh; thiết kế UI khóa `E`/`M` ở [ui_contract.md](ui_contract.md) | HANH-05 | PA04 TC-03 | NOT RUN | 14/12/2026 |
| PA04 TC-04 | Ollama error/retry | Partial | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) | DUONG-05 | PA04 TC-04 | NOT RUN | 14/12/2026 |
| PA04 TC-05 | History list | Partial | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) | HA-05 | PA04 TC-05 | NOT RUN | 14/12/2026 |
| PA04 TC-06 | Fuzzy search | Missing | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) | HA-05 | PA04 TC-06 | NOT RUN | 14/12/2026 |
| PA04 TC-07 | Alias overwrite | Missing | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) | HANH-05 | PA04 TC-07 | NOT RUN | 14/12/2026 |
| PA04 TC-08 | JSON schema và đọc lại sau restart | Partial | `EnvironmentContext.to_dict` đủ trường; `HistoryStore` còn schema cũ | HA-03, HA-05, HAO-04 | `test_environment_context_immutability_and_dict`; PA04 TC-08 | PASS schema snapshot riêng; TC-08 toàn luồng NOT RUN | 13/12/2026 |
| PA04 TC-09 | Malformed aliases JSON | Missing | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) | HANH-05 | PA04 TC-09 | NOT RUN | 14/12/2026 |
| PA04 TC-10 | Whitespace input | Partial | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) | DUONG-05 | PA04 TC-10 | NOT RUN | 14/12/2026 |

## Bằng chứng HAO-01 và HAO-03

- Ngày 13/12/2026, kiểm tra trên working tree từ `9bfcb14` (commit/PR triển khai chưa có).
- `pytest --cov=ezcli --cov-report=term-missing --ignore=tests/test_markdown_links.py -k 'not handle_generation_error_updates_result_area and not describe_action_requests_explanation_in_background'` đạt 118 test.
- Full suite chưa hoàn tất. Hai test worker TUI trên timeout trên baseline. `tests/test_markdown_links.py` fail trên cả baseline lẫn working tree vì ảnh/sơ đồ PA01–02 bị thiếu và hai link trong bug report trỏ sai thư mục.

## Mâu thuẫn cần chốt

- PA01 §7 và PA04 dùng lại ID TC với mục tiêu khác nhau, ví dụ PA01 TC-02 đo latency và PA04 TC-02 kiểm tra giải thích/hủy. Ghi rõ nguồn khi dẫn test case.
- PA04 TC-05/06 dùng `.ezcli_history.json` trong cwd, TC-08 dùng `~/.local/share/ezcli/history.json`. Đề xuất một nguồn duy nhất theo TC-08; nhóm xác nhận và cập nhật PA liên quan trước nghiệm thu.
- TC01 cần fixture history ban đầu hoặc kiểm tra tăng đúng một bản ghi.
- TC03 dùng mock LLM và executor spy để kiểm tra blocked mà không thực thi lệnh nguy hiểm.
- TUI giữ `[M]odify` cho `SAFE`/`WARNING` (khóa `E`/`M` ở `BLOCKED` theo `PA02 UC01 6b`) và hỗ trợ phím `Y`/`N` trong `ConfirmScreen`, đồng thời đề xuất `N`/`Esc` tại `ConfirmScreen` quay về `REVIEW` (khác `PA02 UC01 8b` về `IDLE`) và nạp lệnh từ History đi vào `REVIEW` (khác câu chữ bước 7 `PA02 UC02`); chi tiết ở [ui_contract.md](ui_contract.md), chờ nhóm chốt trên PR #17.
- PA02 §5.2 chỉ mô tả menu hiện khi gõ `/`. Hành vi bàn phím (Enter gửi prompt đã gõ, chỉ prompt `/` mới chuyển sang menu; Esc đóng menu từ prompt; con trỏ ở cuối sau khi chọn) chưa có trong PA02; nhóm xác nhận và bổ sung trước nghiệm thu. PA02 §5.2 cũng chỉ nêu `/history` làm ví dụ, còn `SLASH_COMMANDS` có thêm `/plugin`.
## Release gate

TC01–10 phải có kết quả thực tế và bằng chứng; các yêu cầu chưa đạt phải ghi blocker, owner và quyết định phạm vi. Không tính tỷ lệ Verified là code coverage. Báo cáo riêng Must/Should/Could sau khi xác nhận priority từ PA01.
