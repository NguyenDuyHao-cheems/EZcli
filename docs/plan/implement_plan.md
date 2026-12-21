# Implementation plan — EZcli

12/12/2026–26/12/2026 (ICT). Deadline là cuối ngày, năm 2026. Baseline: branch `dev`, audit 12/12. Phân công đề xuất theo module, chưa xác nhận năng lực/lịch cá nhân.

## 1. Tổng thể

| Thành viên | Vai trò | Phạm vi |
|---|---|---|
| Hào | Technical lead | Domain, core, tích hợp |
| Hà | Data & History | JSON, config, history, fuzzy search |
| Hạnh | Safety & Alias | Rules, alias CRUD |
| Dương | TUI & Integration | Textual, UI, acceptance |

| Phase | Thời gian | Exit gate |
|---|---|---|
| Foundation | 12–14/12 | PA baseline, schema/interface được review |
| Implementation | 15–19/12 | Module và unit tests sẵn sàng |
| Integration | 20–23/12 | UC01–03 tích hợp |
| Testing & Release | 24–26/12 | TC01–10 có kết quả, demo |

Mỗi task phải có PR vào dev, test phù hợp và ghi bằng chứng cho các mã PA bị ảnh hưởng trên [PA matrix issue](https://github.com/NguyenDuyHao-cheems/EZcli/issues/46). Không coi test chưa chạy là PASS. FR11/plugin mở rộng là stretch; không làm chậm UC01–03. Nếu tài liệu PA mâu thuẫn, ghi blocker và thống nhất trước khi sửa. Họp ngắn hằng ngày; review tại mỗi exit gate. DoD chung: review, test, lint/type check liên quan, không bypass safety, PR dẫn link bằng chứng PA hoặc nêu lý do không ảnh hưởng. Dự án không sử dụng CI; các kiểm tra chất lượng được chạy thủ công theo lệnh đã thống nhất.

## 2. Task từng thành viên

> GitHub Issues là nguồn trạng thái/assignee/progress trực tiếp từ 19/12/2026. Bảng dưới giữ nguyên phạm vi, deadline, DoD và dependency của plan, không cập nhật checkbox trạng thái ở hai nơi. Xem [Task workflow](task_workflow.md) và [Issues](https://github.com/NguyenDuyHao-cheems/EZcli/issues?q=is%3Aissue+label%3Aezcli-task).

### Hào

| ID task | Deadline | Input | Output | DoD | Mô tả task | Phụ thuộc |
|---|---|---|---|---|---|---|
| [HAO-01](https://github.com/NguyenDuyHao-cheems/EZcli/issues/23) | 14/12 | PA01–04, audit | PA baseline, domain models, interfaces | Agent đối chiếu schema và contract với PA trong repo; miễn review toàn nhóm cho HAO-01 và HAO-03 | Ghi baseline và contract trước khi triển khai HAO-03 |  |
| [HAO-03](https://github.com/NguyenDuyHao-cheems/EZcli/issues/24) | 18/12 | Domain, context, execution | Context snapshot, ExecutionResult | Đủ trường PA03; đo duration; test timeout và confirmation | Mở rộng context và execution | HAO-01 |
| [HAO-04](https://github.com/NguyenDuyHao-cheems/EZcli/issues/33) | 21/12 | Storage, safety, execution | CommandService thống nhất | Một pipeline; không chạy khi blocked hoặc chưa xác nhận; lưu đúng một lần; giữ explanation | Điều phối core và loại bỏ ghi trùng | HAO-03, HA-03, HANH-02 |
| [HAO-05](https://github.com/NguyenDuyHao-cheems/EZcli/issues/41) | 26/12 | PR, matrix, test results | Release candidate, README, demo | TC01–10 có bằng chứng hoặc blocker rõ; kiểm tra thủ công đạt; benchmark NFR01 | Review tích hợp, nghiệm thu và release | HAO-04, HA-05, HANH-05, DUONG-05 |

### Hà

| ID task | Deadline | Input | Output | DoD | Mô tả task | Phụ thuộc |
|---|---|---|---|---|---|---|
| [HA-01](https://github.com/NguyenDuyHao-cheems/EZcli/issues/25) | 14/12 | PA03, HAO-01 | Storage contract, fixtures | Thống nhất đường dẫn, schema, lỗi và migration với nhóm | Thiết kế JSON storage | HAO-01 |
| [HA-02](https://github.com/NguyenDuyHao-cheems/EZcli/issues/28) | 17/12 | Storage contract | JSON helper, config store | Atomic write; giữ file lỗi; test malformed JSON và I/O | Xây dựng storage dùng chung và config | HA-01 |
| [HA-03](https://github.com/NguyenDuyHao-cheems/EZcli/issues/30) | 19/12 | History model, JSON helper | HistoryStore | Đủ schema TC08; FIFO 1000; timestamp nhất quán; test append/migration | Hoàn thiện history repository | HA-02 |
| [HA-04](https://github.com/NguyenDuyHao-cheems/EZcli/issues/34) | 21/12 | HistoryStore | History service/search API | Mới nhất trước; fuzzy search, chi tiết, nạp lại; test rỗng và no match | Hoàn thiện UC02 backend | HA-03 |
| [HA-05](https://github.com/NguyenDuyHao-cheems/EZcli/issues/38) | 24/12 | History UI, fixtures | TC05/06/08 evidence | Kiểm tra một nguồn dữ liệu, schema, tìm kiếm; ghi bằng chứng trên PA matrix issue | Kiểm thử tích hợp history | HA-04, DUONG-03, HAO-04 |

### Hạnh

| ID task | Deadline | Input | Output | DoD | Mô tả task | Phụ thuộc |
|---|---|---|---|---|---|---|
| [HANH-01](https://github.com/NguyenDuyHao-cheems/EZcli/issues/26) | 14/12 | PA02–03, safety code | Rule catalog, alias contract | Rule IDs và phân loại có fixture; contract thống nhất | Thiết kế safety và alias | HAO-01 |
| [HANH-02](https://github.com/NguyenDuyHao-cheems/EZcli/issues/31) | 19/12 | Rule catalog, storage helper | SafetyRule store, checker | SAFE/WARNING/BLOCKED; matched_rules; kiểm tra lại trước execution; test ví dụ PA | Hoàn thiện safety checker | HANH-01, HA-02 |
| [HANH-03](https://github.com/NguyenDuyHao-cheems/EZcli/issues/32) | 19/12 | Alias contract, storage helper | AliasStore | CRUD, validation BR05; file lỗi được bảo toàn; test duplicate | Triển khai alias persistence | HANH-01, HA-02 |
| [HANH-04](https://github.com/NguyenDuyHao-cheems/EZcli/issues/35) | 21/12 | AliasStore | AliasService | Ghi đè chỉ khi xác nhận; không ghi khi hủy; test đầy đủ | Hoàn thiện UC03 backend | HANH-03 |
| [HANH-05](https://github.com/NguyenDuyHao-cheems/EZcli/issues/39) | 24/12 | Safety, alias UI | TC03/07/09 evidence | Test bằng mock/fixture an toàn; xác minh không chạy blocked; ghi bằng chứng trên PA matrix issue | Kiểm thử safety và alias | HANH-02, HANH-04, DUONG-04 |

### Dương

| ID task | Deadline | Input | Output | DoD | Mô tả task | Phụ thuộc |
|---|---|---|---|---|---|---|
| [DUONG-01](https://github.com/NguyenDuyHao-cheems/EZcli/issues/27) | 14/12 | PA02–04, TUI | [UI flow và contract](ui_contract.md) | Keyboard-first; thống nhất màn hình và trạng thái với nhóm | Thiết kế UI theo use case | HAO-01 |
| [DUONG-02](https://github.com/NguyenDuyHao-cheems/EZcli/issues/29) | 19/12 | UI flow, mock service | Core TUI | Sửa q; nhãn và lý do safety; confirmation; reset state; lỗi Ollama tiếng Việt; worker execution | Hoàn thiện UC01 UI bằng mock | DUONG-01 |
| [DUONG-03](https://github.com/NguyenDuyHao-cheems/EZcli/issues/36) | 22/12 | History API | History UI | Danh sách, fuzzy search, chi tiết, nạp lại; test keyboard và empty state | Tích hợp UC02 | HA-04, DUONG-02 |
| [DUONG-04](https://github.com/NguyenDuyHao-cheems/EZcli/issues/37) | 23/12 | Alias API | Alias UI | CRUD, xác nhận ghi đè, hiển thị lỗi; test keyboard | Tích hợp UC03 | HANH-04, DUONG-02 |
| [DUONG-05](https://github.com/NguyenDuyHao-cheems/EZcli/issues/40) | 25/12 | Core service, UI, PA04 | TC01/02/04/10 evidence, demo | Test xác nhận/hủy, retry, whitespace; không ghi khi hủy; regression UI; ghi bằng chứng trên PA matrix issue | Kiểm thử end-to-end và demo | HAO-04, DUONG-03, DUONG-04 |

## 3. Baseline và contract HAO-01

Baseline làm việc tại commit `9bfcb14` gồm [PA01](../PA/PA01.md),
[PA02](../PA/PA02_Nhom09.md), [PA03](../PA/PA03_Nhom09.html) và
[PA04](../PA/PA04_Nhom09.md). Phiên bản chính thức ngoài repo chưa xác minh.
Ghi mâu thuẫn và kết quả kiểm tra trên [PA matrix issue](https://github.com/NguyenDuyHao-cheems/EZcli/issues/46).

- `domain.models.EnvironmentContext` là snapshot bất biến của một yêu cầu,
  gồm `context_id` (UUID), `working_directory`, `current_shell`,
  `os_distribution`, `git_branch` (có thể null) và `captured_at` (ISO 8601
  có múi giờ khi serialize). HAO-04 dùng lại `PreparedCommand.context`
  khi tạo lịch sử.
- `domain.models.ExecutionResult` cung cấp `status`, `safety`, `stdout`,
  `stderr`, `exit_code` và `execution_duration_ms`. Thời lượng tính bằng
  mili-giây cho lần thử chạy Bash và là null khi bị chặn hoặc chưa xác nhận.
- Contract JSON PA03 `HistoryEntry` gồm `history_id`, `context_id`, `config_id`,
  `prompt`, `command`, `explanation`, `model_name`, `safety_level`, `status`,
  `exit_code`, `stdout`, `stderr`, `execution_duration_ms`, `timestamp`,
  đối tượng `context` và mảng `matched_rules`. `context.context_id` phải trùng
  `context_id` của bản ghi. Mỗi rule match có `match_id`, `history_id`,
  `rule_id`, `matched_text`, `evaluated_at`. PA03 yêu cầu `exit_code`,
  `stdout`, `stderr` và `execution_duration_ms` là null khi lệnh chưa chạy.
  HA-03 phụ trách serialize và migration. HAO-04 nối snapshot, kết quả thực
  thi và thông tin safety vào một lần ghi.

## 4. Contract HANH-01

Đặc tả chi tiết cho `HANH-01` (phạm vi Safety Rule Catalog, schema `SafetyRule`/`RuleMatch`, mở rộng `SafetyResult`, đường dẫn XDG đề xuất, validation `BR-05`, API `AliasStore`/`AliasService` và phân loại ngoại lệ) được chốt tại [safety_alias_contract.md](safety_alias_contract.md).

Bộ fixture và test xác minh contract đặt tại:

- `tests/fixtures/safety_rules_default.json` (9 rule mặc định đầy đủ 7 trường `PA03` với UUID v4 cố định).
- `tests/fixtures/safety_cases.json` (35 ca phân loại `safe`, `warning`, `blocked`, multi-warning, biến thể cờ tách/dài của `rm`, `chmod 777` cho `BUG-11`, chống false positive và chuỗi rỗng).
- `tests/fixtures/aliases_valid.json`, `tests/fixtures/aliases_malformed.json`, `tests/fixtures/alias_validation_cases.json` (mẫu `PA03`, `PA04 TC-07/TC-09` và `BR-05`).
- `tests/test_safety_alias_fixtures.py` (unit test xác minh schema, regex và logic tham chiếu, không thực thi lệnh thật).
