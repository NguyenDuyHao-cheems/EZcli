# Implementation plan — EZcli

12/12/2026–26/12/2026 (ICT). Deadline là cuối ngày, năm 2026. Baseline: branch `dev`, audit 12/12. Phân công đề xuất theo module, chưa xác nhận năng lực/lịch cá nhân.

## 1. Tổng thể

| Thành viên | Vai trò | Phạm vi |
|---|---|---|
| Hào | Technical lead | Domain, core, CI, tích hợp |
| Hà | Data & History | JSON, config, history, fuzzy search |
| Hạnh | Safety & Alias | Rules, alias CRUD |
| Dương | TUI & Integration | Textual, UI, acceptance |

| Phase | Thời gian | Exit gate |
|---|---|---|
| Foundation | 12–14/12 | PA baseline, schema/interface được review |
| Implementation | 15–19/12 | Module và unit tests sẵn sàng |
| Integration | 20–23/12 | UC01–03 tích hợp |
| Testing & Release | 24–26/12 | TC01–10 có kết quả, CI xanh, demo |

Mỗi task phải có PR vào dev, test phù hợp và cập nhật [matrix_check.md](matrix_check.md). Không coi test chưa chạy là PASS. FR11/plugin mở rộng là stretch; không làm chậm UC01–03. Nếu tài liệu PA mâu thuẫn, ghi blocker và thống nhất trước khi sửa. Họp ngắn hằng ngày; review tại mỗi exit gate. DoD chung: review, test, lint/type check liên quan, không bypass safety, matrix có bằng chứng.

## 2. Task từng thành viên

### Hào

| ID task | Deadline | Input | Output | DoD | Mô tả task | Phụ thuộc |
|---|---|---|---|---|---|---|
| HAO-01 | 14/12 | PA01–04, audit | PA baseline, domain models, interfaces | Schema và contract được cả nhóm review; tài liệu PA đúng phiên bản có trong repo | Đồng bộ tài liệu, thống nhất schema và interface trước khi code |  |
| HAO-02 | 15/12 | CI, AGENTS.md | CI dev, quy trình PR | CI chạy cho PR vào dev; không bỏ quality gate | Sửa CI và quy trình tích hợp |  |
| HAO-03 | 18/12 | Domain, context, execution | Context snapshot, ExecutionResult | Đủ trường PA03; đo duration; test timeout và confirmation | Mở rộng context và execution | HAO-01 |
| HAO-04 | 21/12 | Storage, safety, execution | CommandService thống nhất | Một pipeline; không chạy khi blocked hoặc chưa xác nhận; lưu đúng một lần; giữ explanation | Điều phối core và loại bỏ ghi trùng | HAO-03, HA-03, HANH-02 |
| HAO-05 | 26/12 | PR, matrix, test results | Release candidate, README, demo | CI xanh; TC01–10 có bằng chứng hoặc blocker rõ; benchmark NFR01 | Review tích hợp, nghiệm thu và release | HAO-04, HA-05, HANH-05, DUONG-05 |

### Hà

| ID task | Deadline | Input | Output | DoD | Mô tả task | Phụ thuộc |
|---|---|---|---|---|---|---|
| HA-01 | 14/12 | PA03, HAO-01 | Storage contract, fixtures | Thống nhất đường dẫn, schema, lỗi và migration với nhóm | Thiết kế JSON storage | HAO-01 |
| HA-02 | 17/12 | Storage contract | JSON helper, config store | Atomic write; giữ file lỗi; test malformed JSON và I/O | Xây dựng storage dùng chung và config | HA-01 |
| HA-03 | 19/12 | History model, JSON helper | HistoryStore | Đủ schema TC08; FIFO 1000; timestamp nhất quán; test append/migration | Hoàn thiện history repository | HA-02 |
| HA-04 | 21/12 | HistoryStore | History service/search API | Mới nhất trước; fuzzy search, chi tiết, nạp lại; test rỗng và no match | Hoàn thiện UC02 backend | HA-03 |
| HA-05 | 24/12 | History UI, fixtures | TC05/06/08 evidence | Kiểm tra một nguồn dữ liệu, schema, tìm kiếm; cập nhật matrix | Kiểm thử tích hợp history | HA-04, DUONG-03, HAO-04 |

### Hạnh

| ID task | Deadline | Input | Output | DoD | Mô tả task | Phụ thuộc |
|---|---|---|---|---|---|---|
| HANH-01 | 14/12 | PA02–03, safety code | Rule catalog, alias contract | Rule IDs và phân loại có fixture; contract thống nhất | Thiết kế safety và alias | HAO-01 |
| HANH-02 | 19/12 | Rule catalog, storage helper | SafetyRule store, checker | SAFE/WARNING/BLOCKED; matched_rules; kiểm tra lại trước execution; test ví dụ PA | Hoàn thiện safety checker | HANH-01, HA-02 |
| HANH-03 | 19/12 | Alias contract, storage helper | AliasStore | CRUD, validation BR05; file lỗi được bảo toàn; test duplicate | Triển khai alias persistence | HANH-01, HA-02 |
| HANH-04 | 21/12 | AliasStore | AliasService | Ghi đè chỉ khi xác nhận; không ghi khi hủy; test đầy đủ | Hoàn thiện UC03 backend | HANH-03 |
| HANH-05 | 24/12 | Safety, alias UI | TC03/07/09 evidence | Test bằng mock/fixture an toàn; xác minh không chạy blocked; cập nhật matrix | Kiểm thử safety và alias | HANH-02, HANH-04, DUONG-04 |

### Dương

| ID task | Deadline | Input | Output | DoD | Mô tả task | Phụ thuộc |
|---|---|---|---|---|---|---|
| DUONG-01 | 14/12 | PA02–04, TUI | UI flow và contract | Keyboard-first; thống nhất màn hình và trạng thái với nhóm | Thiết kế UI theo use case | HAO-01 |
| DUONG-02 | 19/12 | UI flow, mock service | Core TUI | Sửa q; nhãn và lý do safety; confirmation; reset state; lỗi Ollama tiếng Việt; worker execution | Hoàn thiện UC01 UI bằng mock | DUONG-01 |
| DUONG-03 | 22/12 | History API | History UI | Danh sách, fuzzy search, chi tiết, nạp lại; test keyboard và empty state | Tích hợp UC02 | HA-04, DUONG-02 |
| DUONG-04 | 23/12 | Alias API | Alias UI | CRUD, xác nhận ghi đè, hiển thị lỗi; test keyboard | Tích hợp UC03 | HANH-04, DUONG-02 |
| DUONG-05 | 25/12 | Core service, UI, PA04 | TC01/02/04/10 evidence, demo | Test xác nhận/hủy, retry, whitespace; không ghi khi hủy; regression UI; cập nhật matrix | Kiểm thử end-to-end và demo | HAO-04, DUONG-03, DUONG-04 |
