# PA compliance matrix — EZcli

Baseline 12/12/2026, branch dev. Đây là baseline audit tĩnh, không phải kết quả nghiệm thu. HAO-01 dùng bốn tài liệu PA tại commit `9bfcb14` theo [baseline](implement_plan.md#3-baseline-và-contract-hao-01). Phiên bản chính thức ngoài repo chưa xác minh.

## Quy ước

- Missing: chưa thấy implementation; Partial: có một phần hoặc chưa đủ bằng chứng; Unverified: chưa xác minh; Implemented: code đầy đủ nhưng chưa nghiệm thu; Verified: test thực tế đạt và có bằng chứng; Blocked: có trở ngại ghi rõ.
- Evidence phải có path/symbol, test command hoặc test ID, kết quả thực tế, commit/PR và ngày kiểm tra. Không ghi PASS nếu chưa chạy. Tách test fail khỏi trạng thái implementation.
- Mỗi dòng có owner suy ra từ task ID trong [implement_plan.md](implement_plan.md). Cập nhật khi thay đổi code/test/PA, cùng PR. Khi regression, hạ trạng thái và ghi blocker.

## Matrix

| PA / ID | Tiêu chí | Status | Evidence hiện tại | Task | Verification | Kết quả / blocker | Updated |
|---|---|---|---|---|---|---|---|
| PA01 FR-01–03 | Nhập prompt, sinh và hiển thị Bash | Partial | `tui.PromptTextArea`, `tui.EZcliApp`, `llm/`, [ui_contract.md](ui_contract.md) | DUONG-01, DUONG-02 | `tests/unit/test_tui.py`; PA04 TC-01 | PASS unit test mock UC01 (nhập `q`, `Ctrl+Q`, bỏ khoảng trắng, nhãn safety); PA04 TC-01 E2E NOT RUN | 19/12/2026 |
| PA01 FR-04 / NFR-03–04; PA02 BR-01–02 | Safety và xác nhận | Partial | `safety.SafetyRuleStore`, `safety.check_command`, `execution.execute_command`, `tui.EZcliApp`, `tui.ConfirmScreen`, [ui_contract.md](ui_contract.md) | HANH-02, HAO-03, HAO-04, DUONG-01, DUONG-02 | `tests/test_safety.py`, `tests/test_safety_store.py`, `tests/test_execution.py`, `tests/unit/test_tui.py` | PASS `check_command()` thật trên 35 ca mẫu + `matched_rules`, chặn `rm -r -f` không gọi `subprocess.run`, TUI mock kiểm tra nhãn/lý do `WARNING`/`BLOCKED`, khóa `E`/`M` khi `BLOCKED`, `Y`/`N`/`Esc` và focus an toàn trên `ConfirmScreen`, re-check sau `Modify` (chặn lệnh nhiều dòng); chờ `HAO-04` nối `matched_rules` vào history và PA04 TC-01/03 E2E NOT RUN | 20/12/2026 |
| PA01 FR-05–06 | Thực thi và giải thích | Partial | `execution.execute_command`, `tui.EZcliApp._execute_in_background`, `tui.EZcliApp._explain_in_background`, [ui_contract.md](ui_contract.md) | HAO-03, HAO-04, DUONG-01, DUONG-02 | `tests/test_execution.py`, `tests/unit/test_tui.py` | PASS worker thực thi/giải thích (gồm lệnh trả exit code khác 0 + `stderr`), reset state và giữ `explanation` trong `PreparedCommand` trên mock; PA04 TC-01/02 E2E NOT RUN | 19/12/2026 |
| PA01 FR-07; PA02 UC02/BR-04 | History, FIFO 1000 | Partial | `src/ezcli/storage/history_store.py`, `src/ezcli/storage/history_mapping.py`, `src/ezcli/storage/validation.py`, `tests/test_storage_history_store.py`, `tests/test_storage_history_mapping.py`, `history/`, `tui/`, [ui_contract.md](ui_contract.md) | HA-03, HA-04, DUONG-01, DUONG-03 | `uv run pytest tests/test_storage_history_store.py tests/test_storage_history_mapping.py -q`; PA04 TC-05/08 | PASS 100 test tầng lưu trữ (19/12/2026): FIFO 1000, ghi và đọc lại, migration; chưa commit/PR; chưa nối `history/`/`tui/` (HAO-04), UI đọc `/history` và E2E NOT RUN | 19/12/2026 |
| PA01 FR-08; PA02 UC03/BR-05 | Alias CRUD, validation | Partial | [safety_alias_contract.md](safety_alias_contract.md), [ui_contract.md](ui_contract.md), `domain.models.CommandAlias`, `safety.aliases.AliasStore`, `tests/fixtures/aliases_valid.json`, `tests/fixtures/alias_validation_cases.json` | HANH-01, HANH-03, HANH-04, DUONG-01, DUONG-04 | `tests/test_alias_store.py`, `tests/test_safety_alias_fixtures.py`; PA04 TC-07/09 | PASS `AliasStore` load/save/upsert/delete/clear source và 6 BR-05, atomic read/malformed handling (20/12); chờ `AliasService` và UI UC03 | 20/12/2026 |
| PA01 FR-09 | Context hỗ trợ sinh command | Verified | `context.get_environment_context`, `application.CommandService.prepare_command` | HAO-03 | `tests/test_context.py`, `test_prepare_command_returns_safe_result` | PASS kiểm tra snapshot được truyền vào LLM mock | 13/12/2026 |
| PA01 FR-10 | Fuzzy history | Missing | `history/`, [ui_contract.md](ui_contract.md) | HA-04, DUONG-01, DUONG-03 | PA04 TC-06 | Thiết kế UI lọc mờ chờ chốt; chưa có code, NOT RUN | 14/12/2026 |
| PA01 FR-11 | Knowledge lookup | Unverified | plugins/ chỉ quản lý cài đặt | HAO-05 (stretch) |  | NOT RUN | 12/12/2026 |
| PA01 NFR-01 | Latency mục tiêu ≤1s | Unverified | Chưa benchmark | HAO-05 | Benchmark | NOT RUN | 12/12/2026 |
| PA01 NFR-02; PA02 BR-03 | Local processing/data | Partial | llm/ local mặc định | HAO-04 | Local integration | NOT RUN | 12/12/2026 |
| PA01 NFR-05 | Linux/Bash | Partial | `execution.execute_command` | HAO-03 | `test_bash_smoke_in_requested_directory`, `test_missing_working_directory_does_not_run_bash_elsewhere` | PASS trên Linux/Bash; full suite chưa hoàn tất | 13/12/2026 |
| PA01 NFR-06–07 | JSON, xử lý lỗi | Partial | `src/ezcli/storage/`, `docs/plan/storage_contract.md`, `history/`, `tui.format_llm_error`, `tui.EZcliApp._show_execution_result`, [ui_contract.md](ui_contract.md) | HA-01, HA-02, HA-03, HAO-04, DUONG-01, DUONG-02 | `python tests/validate_fixtures.py`; `tests/test_storage_json_store.py`; `tests/test_storage_history_store.py`; `tests/test_storage_history_mapping.py`; `tests/unit/test_tui.py`; PA04 TC-04/08/09 | PASS ghi nguyên tử, giữ nguyên tệp JSON hỏng, lỗi I/O và quyền tệp (`test_storage_json_store.py`, 17/12); PASS 100 test lịch sử (19/12); TUI báo lỗi Ollama tiếng Việt; chưa commit/PR; chưa nối `storage/` vào `history/` và E2E NOT RUN | 19/12/2026 |
| PA01 NFR-08 | Maintainability | Partial | `tests/`, `pyproject.toml` | HAO-05 | Ruff, mypy, pytest, build thủ công | Ruff, mypy, build PASS; pytest còn lỗi baseline bên dưới | 13/12/2026 |
| PA02 UC01 | Sinh, xác nhận, thực thi | Partial | `application.CommandService.prepare_command`, `tui.EZcliApp`, `tui.ConfirmScreen`, `execution.execute_command`, [ui_contract.md](ui_contract.md) | HAO-03, HAO-04, DUONG-01, DUONG-02 | `tests/unit/test_tui.py` (41/41) | PASS 41/41 unit test mock TUI UC01 (worker nền, exit code khác 0, reset state, khóa phím khi chạy, `Y`/`N`/`Esc`, `ModifyScreen` không rò sự kiện lên Ollama, lỗi Ollama tiếng Việt); chờ `HAO-04` và PA04 TC-01–04/10 E2E NOT RUN | 19/12/2026 |
| PA02 §5.2 | Màn hình gợi ý lệnh hệ thống: gõ `/` hiện menu lệnh kèm mô tả | Verified | `tui.CommandOptionList`, `tui.PromptTextArea._on_key`, `tui.EZcliApp.on_text_area_changed`, `on_command_selected`, `tui.commands.SLASH_COMMANDS`  | PR #16 | `test_enter_submits_typed_command_not_menu`, `test_down_enter_fills_without_submit`, `test_escape_closes_menu_from_prompt`, `test_abort_action_resets_prepared_command`, `test_show_result_displays_shell_style_directory` | PASS 3/3 test bàn phím | 15/12/2026 |
| PA03 SystemConfig | config.json | Partial | `src/ezcli/storage/config_store.py`, `SystemConfig`, `validate_config`; `storage.paths`; `docs/plan/storage_contract.md` §1–§2, §4, §10 | HA-01, HA-02, HA-03 | `tests/test_storage_config_store.py`, `tests/test_storage_paths.py` | PASS tạo config mặc định lần đầu, từ chối giá trị sai mà không ghi đĩa, giữ `config_id` khi cập nhật (17/12); `config_store.py` hiện diện trong gói `HA-03`; chưa nối vào ứng dụng | 19/12/2026 |
| PA03 EnvironmentContext | Context schema | Verified | `domain.models.EnvironmentContext.to_dict`, `context.get_environment_context` | HAO-01, HAO-03 | `tests/test_context.py`, `test_edit_and_confirm_reuse_generation_directory` | PASS đủ 6 trường, nhánh tùy chọn, snapshot xuyên suốt; lưu lịch sử theo hàng TC-08 | 13/12/2026 |
| PA03 HistoryEntry | History schema, stdout/stderr/duration | Partial | `src/ezcli/storage/history_store.py`, `src/ezcli/storage/history_mapping.py`, `tests/fixtures/storage/migration/history_legacy_v0_domain_entry.json`, `docs/plan/storage_contract.md` §2.1, §6, §11 | HA-01, HA-03, HAO-01, HAO-04 | `uv run pytest tests/test_storage_history_store.py tests/test_storage_history_mapping.py -q`; PA04 TC-08; `python tests/validate_fixtures.py` | PASS 100 test (19/12/2026): ghi đủ trường PA03 và đọc lại sau khởi động lại; FIFO 1000 báo id bị loại; từ chối bản ghi sai thời gian, trùng khóa hoặc sai khóa ngoại mà không ghi đĩa; ánh xạ ExecutionResult/EnvironmentContext; từ chối file định dạng cũ và giữ nguyên file. Chưa nối HAO-04, chưa commit/PR, giữ Partial | 19/12/2026 |
| PA03 HistoryEntry.execution_duration_ms | Thời lượng ở kết quả thực thi | Verified | `domain.models.ExecutionResult`, `execution.execute_command` | HAO-03 | `tests/test_execution.py` | PASS success, nonzero, timeout, lỗi khởi chạy và không có thời lượng khi không chạy; lưu JSON theo hàng TC-08 | 13/12/2026 |
| PA03 SafetyRule/HistoryRuleMatch | Rules JSON, matched_rules | Partial | `domain.models.SafetyRule`, `domain.models.RuleMatch`, `safety.rules.DEFAULT_SAFETY_RULES`, `safety.store.SafetyRuleStore`, `safety.check_command` | HANH-02, HAO-04 | `tests/test_safety.py`, `tests/test_safety_store.py`; PA04 TC-03/08 | PASS store `safety_rules.json` (khởi tạo mặc định, atomic write, bảo toàn JSON hỏng, cấm tắt rule `blocked` mặc định) và `matched_rules` trên 35 ca mẫu (20/12); chờ `HAO-04` ánh xạ sang `HistoryRuleMatch` trong `history.json` | 20/12/2026 |
| PA03 CommandAlias | aliases.json | Verified | Contract HANH-01 tại `docs/plan/safety_alias_contract.md`, `domain.models.CommandAlias`, `safety.aliases.AliasStore`, `tests/fixtures/aliases_valid.json`, `tests/fixtures/aliases_malformed.json` | HANH-03 | `tests/test_alias_store.py`, `tests/test_safety_alias_fixtures.py`; PA04 TC-07/09 | PASS schema fixture, round-trip, duplicate, malformed/atomic read và source-history cleanup (20/12) | 20/12/2026 |
| PA03 Plugin | Plugin catalog persistence | Partial | plugins/ hardcode | HAO-05 (stretch) | Plugin tests | NOT RUN | 12/12/2026 |
| PA04 TC-01 | Safe execution | Partial | `tui.EZcliApp`, `tui.ConfirmScreen`, [ui_contract.md](ui_contract.md) | DUONG-02, DUONG-05 | `test_keyboard_y_executes_in_worker_locks_keys_and_resets_state`; PA04 TC-01 | PASS mock TUI (`Y` xác nhận, worker thực thi, reset state); E2E với Ollama/Bash NOT RUN | 19/12/2026 |
| PA04 TC-02 | Explain/cancel | Partial | `tui.EZcliApp`, `tui.ConfirmScreen`, [ui_contract.md](ui_contract.md) | DUONG-02, DUONG-05 | `test_describe_action_requests_explanation_in_background`, `test_confirm_screen_keyboard_n_and_esc_return_to_review_without_history`; PA04 TC-02 | PASS mock TUI (giải thích, hủy `ConfirmScreen` và `REVIEW` không ghi history); E2E NOT RUN | 19/12/2026 |
| PA04 TC-03 | Blocked command | Partial | `safety.check_command`, `execution.execute_command`, `tui.EZcliApp`, [ui_contract.md](ui_contract.md); fixture `tests/fixtures/safety_cases.json` | DUONG-02, HANH-02, HANH-05 | `tests/test_safety.py`, `tests/test_safety_alias_fixtures.py`, `test_blocked_command_denies_execute_and_modify_but_allows_describe`; PA04 TC-03 | PASS 35 ca mẫu qua `check_command()` thật, `execute_command()` chặn `rm -r -f` không gọi Bash, mock TUI khóa `E`/`M`; E2E với Ollama/Bash NOT RUN | 20/12/2026 |
| PA04 TC-04 | Ollama error/retry | Partial | `tui.format_llm_error`, `tui.EZcliApp._show_generation_error`, [ui_contract.md](ui_contract.md) | DUONG-02, DUONG-05 | `test_handle_generation_error_updates_result_area`, `test_ollama_error_allows_retry_when_service_recovers`; PA04 TC-04 | PASS mock TUI báo lỗi tiếng Việt đúng đặc tả, giữ prompt và retry thành công; E2E tắt/bật Ollama thật NOT RUN | 19/12/2026 |
| PA04 TC-05 | History list | Partial | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) | HA-05 | PA04 TC-05 | NOT RUN | 14/12/2026 |
| PA04 TC-06 | Fuzzy search | Missing | Audit tĩnh; thiết kế UI ở [ui_contract.md](ui_contract.md) | HA-05 | PA04 TC-06 | NOT RUN | 14/12/2026 |
| PA04 TC-07 | Alias overwrite | Missing | Contract `HANH-01` ở [safety_alias_contract.md](safety_alias_contract.md); thiết kế UI ở [ui_contract.md](ui_contract.md); `tests/fixtures/aliases_valid.json`, `tests/fixtures/alias_validation_cases.json` | HANH-05 | `tests/test_safety_alias_fixtures.py`; PA04 TC-07 | PASS fixture `findpy` & validation BR-05 (14/12); toàn luồng UC03 NOT RUN | 14/12/2026 |
| PA04 TC-08 | JSON schema và đọc lại sau restart | Partial | `src/ezcli/storage/history_store.py`, `src/ezcli/storage/history_mapping.py`, `EnvironmentContext.to_dict` đủ trường; `HistoryStore` cũ còn schema cũ | HA-03, HA-05, HAO-04 | `uv run pytest tests/test_storage_history_store.py tests/test_storage_history_mapping.py -q`; `test_environment_context_immutability_and_dict`; PA04 TC-08 | PASS 100 test tầng lưu trữ (19/12/2026), gồm đọc lại sau khởi động lại; schema snapshot PASS; TC-08 toàn luồng NOT RUN | 19/12/2026 |
| PA04 TC-09 | Malformed aliases JSON | Partial | Contract `HANH-01` ở [safety_alias_contract.md](safety_alias_contract.md), `safety.aliases.AliasStore`, `tests/fixtures/aliases_malformed.json` | HANH-03, HANH-05 | `tests/test_alias_store.py`, `tests/test_safety_alias_fixtures.py`; PA04 TC-09 | PASS `StorageReadError` và giữ nguyên bytes file hỏng; xử lý thông báo UI/UC03 NOT RUN | 20/12/2026 |
| PA04 TC-10 | Whitespace input | Partial | `tui.EZcliApp.on_prompt_submitted`, [ui_contract.md](ui_contract.md) | DUONG-02, DUONG-05 | `test_whitespace_prompt_is_ignored_without_llm_or_history`; PA04 TC-10 | PASS mock TUI bỏ qua 3 khoảng trắng, không gọi LLM/Bash/history; E2E NOT RUN | 19/12/2026 |

## Bằng chứng HAO-01 và HAO-03

- Ngày 13/12/2026, kiểm tra trên working tree từ `9bfcb14` (commit/PR triển khai chưa có).
- `pytest --cov=ezcli --cov-report=term-missing --ignore=tests/test_markdown_links.py -k 'not handle_generation_error_updates_result_area and not describe_action_requests_explanation_in_background'` đạt 118 test.
- Full suite chưa hoàn tất. Hai test worker TUI trên timeout trên baseline. `tests/test_markdown_links.py` fail trên cả baseline lẫn working tree vì ảnh/sơ đồ PA01–02 bị thiếu và hai link trong bug report trỏ sai thư mục.

## Bằng chứng HANH-01

- Ngày 14/12/2026, nhánh `docs/safety-alias-contract` (tách từ `dev` tại `61ce5a0`), sau đó merge `dev` (`d3cef60`) và cập nhật theo review ngày 15/12/2026.
- Phạm vi: tài liệu contract [safety_alias_contract.md](safety_alias_contract.md), bộ fixture `tests/fixtures/` (`safety_rules_default.json`, `safety_cases.json`, `aliases_valid.json`, `aliases_malformed.json`, `alias_validation_cases.json`) và `tests/test_safety_alias_fixtures.py`. Không chỉnh sửa `src/`.
- Kết quả chạy kiểm tra (15/12/2026): `uv run pytest tests/test_safety_alias_fixtures.py tests/test_safety.py -v` đạt 12/12 PASSED (commit `3a409bf` bổ sung kiểm tra cờ tách/dài `rm -r -f` và chống false positive cho `chmod`/`chown`); `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` (`strict = true`), `uv run rumdl check` đều PASS; full test suite chưa chạy lại ngoài phạm vi safety/fixture.
## Bằng chứng HA-01 (14–15/12/2026)

| Hạng mục DoD | Kết quả | Còn thiếu |
|---|---|---|
| Đường dẫn | §1 có config dir, data dir, biến `EZCLI_*`, quyền 0700/0600 | D1 chờ cả nhóm chốt |
| Schema | Khớp PA03: 9/14+context+matched_rules/7/7/8 trường, enum, khoảng giá trị, UUID v4, ISO 8601 có múi giờ | Phần [đề xuất] §2.1 chờ D8 (Hào, Hạnh). 15/12: §2 đã bổ sung "rule chặn mặc định luôn `is_enabled=true`" và validator bắt được khi nhận danh sách rule mặc định (fixture `rules_default_blocked_disabled`); danh sách thật phải do HANH-01 cung cấp (D12). Đã bỏ ràng buộc "warning phải có match" theo review |
| Lỗi | §5 có 9 mã `StorageError`, đều giữ nguyên tệp cũ, khớp PA03 §3.2 và §4.2.2 | D4 (tệp hỏng, UI nói gì); D2 (timeout lưu thế nào) ảnh hưởng HAO-03/HAO-04 |
| Migration | §6 có chính sách additive, idempotent, strict theo tệp | Chưa đối chiếu định dạng `history.json` mà `dev` đang ghi; D6 chờ chốt |
| Fixtures | Trọn bộ: `valid/` 5 tệp (history 7 bản ghi), `invalid/` 40 tệp + `manifest.json`, `migration/` 1 cặp.  **50/50 đạt** | Chưa có commit/PR; chưa phủ lỗi quyền/I/O; FIFO 1000 để HA-03 sinh trong test |


Kết quả chạy 15/12/2026, bố cục `storage_contract.md` + `tests/validate_fixtures.py` + `tests/fixtures/storage/`:

- `python3 tests/validate_fixtures.py`: **50/50 đạt** = 5 tệp valid + 2 kiểm FK với tệp valid thật + 40 tệp invalid cho đúng mã lỗi kỳ vọng + 3 kiểm migration (legacy bị từ chối trước khi migrate, kết quả khớp expected và giữ trường lạ, idempotent). Lần chạy ngày 14/12 dừng vì `FileNotFoundError` do chỉ nhận được validator và `history.json`; cần chạy lại trên bản có đủ tệp.
- Mỗi tệp invalid đã được xem thông báo lỗi để chắc vỡ đúng lý do định kiểm.
- Sửa theo review 15/12: (1) `alias_name` dùng `fullmatch`, thêm `alias_trailing_newline`; (2) `is_installed=false` ⇒ `installed_at=null`, thêm `plugins_uninstalled_with_timestamp`; (3) bỏ bắt buộc match cho `warning`, thêm bản ghi `warning/success` không match vào `valid/history.json`; (4) thêm kiểm rule chặn mặc định `is_enabled=true`, thêm `rules_default_blocked_disabled`.
- Đột biến trên `history.json` (đã chạy 14/12): `blocked` có stdout, `context_id` lệch, `history_id` trùng (`E_DUPLICATE_PK`), timestamp thiếu múi giờ, `success` với exit 1, `command` hai dòng, `blocked` có 2 rule đều bị bắt đúng. `exit_code` âm được chấp nhận, đúng contract.
- Mã lỗi `E_JSON_MALFORMED`, `E_SHAPE`, `E_SCHEMA_INVALID`, `E_DUPLICATE_PK`, `E_UNIQUE_VIOLATION`, `E_FK_MISSING` khớp contract §5; `E_PERMISSION_DENIED`, `E_IO`, `E_WRITE_BLOCKED_CORRUPT` thuộc JsonStore nên chưa có trong validator.

## Bằng chứng DUONG-02 (19/12/2026)

- Nhánh `feat/duong-02-core-tui` (tách từ `dev` tại `0990b86`), phạm vi `src/ezcli/tui/__init__.py` và `tests/unit/test_tui.py`.
- `uv run python -m pytest tests/unit/test_tui.py --cov=ezcli.tui --cov-report=term-missing -v`: **41/41 PASSED** (gồm 3 test menu slash command của PR #16, 2 test worker cũ chuyển sang `wait_for_complete`, test `ModifyScreen` chặn nổi bọt và từ chối lệnh nhiều dòng, test lệnh/`/history` chứa dấu ngoặc `[...]`, test lệnh thoát mã khác 0 kèm `stderr`, và `/plugin remove fzf` bị chặn). Coverage `src/ezcli/tui/__init__.py` đạt 89%.
- `uv run python -m pytest --cov=ezcli --cov-report=term-missing --ignore=tests/test_markdown_links.py -q`: **241 passed, 3 skipped** (test `chmod` POSIX trên Windows), **1 failed** (`tests/test_execution.py::test_bash_smoke_in_requested_directory` do chạy trên Windows chưa có Linux Bash; cần tái xác minh trên Linux/WSL). Coverage toàn repo đạt 90%.
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run python -m mypy` (`strict = true`), `uv build --no-sources` đều **PASS**.

## Bằng chứng HANH-02 (20/12/2026)

- Nhánh `feat/hanh-02-safety-checker`, phạm vi `src/ezcli/domain/models.py`, `src/ezcli/safety/` (`rules.py`, `store.py`, `__init__.py`), `tests/test_safety.py`, `tests/test_safety_store.py`.
- `uv run pytest tests/test_safety.py tests/test_safety_store.py tests/test_safety_alias_fixtures.py tests/test_execution.py tests/test_application.py -v`: **42 passed, 1 failed** (`test_bash_smoke_in_requested_directory` fail baseline trên Windows do thiếu Linux Bash).
- `uv run ruff check .` → PASS; `uv run ruff format --check src/ezcli/domain/models.py src/ezcli/safety tests/test_safety.py tests/test_safety_store.py` → PASS (lưu ý `scripts/taskboard.py` đã unformatted sẵn từ trước); `uv run mypy` (`strict = true`) → PASS (45 source files).

## Bằng chứng HA-03 (19/12/2026)

Phạm vi: `src/ezcli/storage/` (`__init__.py`, `config_store.py`, `history_mapping.py`, `history_store.py`, `validation.py`), `tests/test_storage_history_store.py`, `tests/test_storage_history_mapping.py`, fixture `tests/fixtures/storage/migration/history_legacy_v0_domain_entry.json`, và `docs/plan/storage_contract.md` §6, §11.

- Lệnh: `uv run pytest tests/test_storage_history_store.py tests/test_storage_history_mapping.py -q`
- Kết quả: **100 passed**, không skip (19/12/2026).

## Mâu thuẫn cần chốt

- PA01 §7 và PA04 dùng lại ID TC với mục tiêu khác nhau, ví dụ PA01 TC-02 đo latency và PA04 TC-02 kiểm tra giải thích/hủy. Ghi rõ nguồn khi dẫn test case.
- PA04 TC-05/06 dùng `.ezcli_history.json` trong cwd, TC-08 dùng `~/.local/share/ezcli/history.json`. Đề xuất một nguồn duy nhất theo TC-08; nhóm xác nhận và cập nhật PA liên quan trước nghiệm thu. HA-01 §1 đề xuất `$XDG_DATA_HOME/ezcli/history.json` (mặc định `~/.local/share/ezcli/history.json`), chờ chốt ở D1.
- TC01 cần fixture history ban đầu hoặc kiểm tra tăng đúng một bản ghi.
- TC03 dùng mock LLM và executor spy để kiểm tra blocked mà không thực thi lệnh nguy hiểm.
- TUI giữ `[M]odify` cho `SAFE`/`WARNING` (khóa `E`/`M` ở `BLOCKED` theo `PA02 UC01 6b`) và hỗ trợ phím `Y`/`N` trong `ConfirmScreen`, đồng thời đề xuất `N`/`Esc` tại `ConfirmScreen` quay về `REVIEW` (khác `PA02 UC01 8b` về `IDLE`) và nạp lệnh từ History đi vào `REVIEW` (khác câu chữ bước 7 `PA02 UC02`); chi tiết ở [ui_contract.md](ui_contract.md), chờ nhóm chốt trên PR #17.
- PA02 §5.2 chỉ mô tả menu hiện khi gõ `/`. Hành vi bàn phím (Enter gửi prompt đã gõ, chỉ prompt `/` mới chuyển sang menu; Esc đóng menu từ prompt; con trỏ ở cuối sau khi chọn) chưa có trong PA02; nhóm xác nhận và bổ sung trước nghiệm thu. PA02 §5.2 cũng chỉ nêu `/history` làm ví dụ, còn `SLASH_COMMANDS` có thêm `/plugin`.
## Release gate

TC01–10 phải có kết quả thực tế và bằng chứng; các yêu cầu chưa đạt phải ghi blocker, owner và quyết định phạm vi. Không tính tỷ lệ Verified là code coverage. Báo cáo riêng Must/Should/Could sau khi xác nhận priority từ PA01.
