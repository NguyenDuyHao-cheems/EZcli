# UI flow và contract — EZcli (DUONG-01)

Thiết kế màn hình, luồng trạng thái, phím tắt và contract giữa TUI với tầng service cho `DUONG-02`–`DUONG-04`, đối chiếu theo [PA02](../PA/PA02_Nhom09.md), [PA03](../PA/PA03_Nhom09.html), [PA04](../PA/PA04_Nhom09.md), [bug_report.md](../bug/bug_report.md) và baseline `HAO-01` trong [implement_plan.md](implement_plan.md).

## 1. Quy ước bàn phím

Mọi màn hình và modal đều điều khiển được bằng bàn phím, không cần dùng chuột. Khi focus nằm trong ô nhập liệu (`#prompt`, ô lọc lịch sử, ô form alias), các phím chữ gõ bình thường, không kích hoạt phím tắt của màn hình. Bỏ việc bắt phím `q` trong `PromptTextArea` và bỏ `Binding("q", priority=True)` (`BUG-05`).

| Phím | Phạm vi | Tác dụng |
|---|---|---|
| `Ctrl+Q` | Toàn ứng dụng | Thoát EZcli |
| `F2` hoặc `/history` | Màn hình chính | Mở màn hình Lịch sử (`UC02`) |
| `F3` hoặc `/alias` | Màn hình chính | Mở màn hình Quản lý alias (`UC03`) |
| `Esc` | Modal / màn hình phụ / đang xem lệnh | Hủy thao tác hoặc quay lại màn hình trước |
| `Tab` / `Shift+Tab` | Form / modal / màn hình phụ | Chuyển focus giữa các ô nhập, danh sách và nút |
| `↑` / `↓` | Danh sách / khung kết quả | Chọn dòng hoặc cuộn nội dung |
| `Enter` | Ô nhập / danh sách | Gửi prompt, xác nhận form hoặc nạp lệnh đang chọn |

- Khi đang xem lệnh ở màn hình chính (`REVIEW`): `E` thực thi (khóa khi `BLOCKED`), `M` sửa lệnh, `D` giải thích, `A` hoặc `Esc` hủy.
- Trong hộp thoại xác nhận (`ConfirmScreen`, xác nhận ghi đè hoặc xóa alias): `Y` đồng ý, `N` hoặc `Esc` hủy. Nút bấm vẫn hiển thị nhưng không cần chuột.

## 2. Luồng màn hình theo Use Case

### 2.1. Màn hình chính — UC01 (`DUONG-02`)

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> GENERATING: Enter (prompt hợp lệ)
    GENERATING --> IDLE: Lỗi Ollama / lỗi LLM (giữ prompt)
    GENERATING --> REVIEW: Trả về PreparedCommand
    REVIEW --> EXPLAINING: D
    EXPLAINING --> REVIEW: Hiện giải thích / lỗi
    REVIEW --> MODIFYING: M
    MODIFYING --> REVIEW: Enter (re-check safety) / Esc
    REVIEW --> CONFIRMING: E (chỉ SAFE / WARNING)
    CONFIRMING --> REVIEW: N / Esc
    CONFIRMING --> EXECUTING: Y
    EXECUTING --> IDLE: Hiện kết quả và reset state
    REVIEW --> IDLE: A / Esc (hủy, không ghi history)
```

- `IDLE`: `#prompt` mở và nhận focus. Nhập rỗng hoặc toàn khoảng trắng rồi nhấn `Enter` thì bỏ qua, không gọi Ollama, không chạy Bash và không ghi lịch sử (`PA04 TC-10`). Các lệnh `/history`, `/alias`, `/plugin ...` xử lý trước khi gọi LLM.
- `GENERATING`: khóa `#prompt`, chạy `prepare_command` trên worker nền để không treo giao diện. Nếu mất kết nối hoặc quá thời gian chờ Ollama thì mở lại `#prompt`, giữ nguyên prompt vừa nhập và hiện đúng câu theo `PA04 TC-04` (`BUG-09`):
  `Không thể kết nối đến dịch vụ Ollama. Vui lòng kiểm tra tiến trình trên máy.`
- `REVIEW`: khóa `#prompt`. Khung kết quả hiện nhãn mức an toàn bằng chữ (`[SAFE]` xanh, `[WARNING]` vàng, `[BLOCKED]` đỏ), câu lệnh Bash, lý do trong `safety.reasons` (khi `WARNING` hoặc `BLOCKED`) và thư mục chụp từ `prepared.context` (`BUG-07`).
  - Với `BLOCKED`: ẩn hoặc vô hiệu hóa `[E]` trên thanh hành động. Nếu bấm `E`, chỉ báo `Lệnh bị chặn và không thể thực thi.` và không mở `ConfirmScreen` (`BR-02`, `PA04 TC-03`).
- `EXPLAINING`: chạy `explain_command` trên worker nền, hiện giải thích tiếng Việt và lưu vào `prepared.generated.explanation` (`BUG-12`). Nếu lệnh đang `BLOCKED`, giữ kèm lý do bị chặn để khớp `PA04 TC-03`.
- `MODIFYING`: `ModifyScreen` nạp sẵn lệnh hiện tại và focus vào ô sửa. Không cho lưu lệnh rỗng; khi lưu thì kiểm tra lại safety, giữ nguyên `prepared.context` và xóa `explanation` cũ nếu lệnh đã đổi.
- `CONFIRMING`: `ConfirmScreen` hiện câu lệnh và mức an toàn; nếu `WARNING` thì nhấn mạnh cảnh báo kèm danh sách `safety.reasons` (`PA02 UC01 6a`). Bấm `N` hoặc `Esc` quay về `REVIEW`, không chạy lệnh và không ghi lịch sử (`BR-01`, `PA04 TC-02`).
- `EXECUTING` → `IDLE`: chạy lệnh trên worker nền (`BUG-10`). Chạy xong thì hiện trạng thái, `exit_code`, `stdout`, `stderr`, đồng thời đặt `_prepared = None`, mở khóa và trả focus về `#prompt` để không bấm nhầm chạy lại lệnh cũ. Nếu bước lưu `history.json` gặp lỗi (`StorageError`), vẫn giữ kết quả chạy lệnh và hiện thêm cảnh báo không lưu được lịch sử, không nuốt lỗi (`BUG-04`, `NFR-07`).

### 2.2. Màn hình Lịch sử — UC02 (`DUONG-03`)

Mở dạng screen riêng bằng `/history` hoặc `F2`, đóng bằng `Esc`. Dùng `Tab` (hoặc `↓` từ ô lọc) để chuyển focus qua lại giữa ô lọc và danh sách.

- Bố cục: ô lọc từ khóa (`Input`) ở trên, danh sách bản ghi ở giữa (mới nhất trước, gồm thời gian, prompt, command, `safety_level`, `exit_code`), khung chi tiết bản ghi đang chọn ở dưới (`stdout`, `stderr`, `exit_code`, `working_directory`).
- Khi lịch sử rỗng (`PA02 UC02 2a`, `PA04 TC-05`): hiện `Chưa có lịch sử thao tác nào được ghi nhận.`, không báo lỗi.
- Lọc mờ (`PA04 TC-06`): gõ vào ô lọc sẽ lọc theo `prompt` và `command`. Không có bản ghi khớp thì báo `Không tìm thấy bản ghi lịch sử phù hợp.`; xóa hết từ khóa thì hiện lại đủ danh sách ban đầu.
- Nạp lại lệnh: nhấn `Enter` trên một bản ghi để đóng màn hình Lịch sử và nạp lệnh cũ về màn hình chính ở trạng thái `REVIEW` (chụp `context` mới, kiểm tra lại safety để người dùng `[E]` chạy lại hoặc `[M]` sửa mà không gọi lại Ollama).
- Lỗi đọc tệp (`NFR-07`): nếu `history.json` sai JSON hoặc lỗi quyền đọc, hiện thông báo lỗi rõ ràng, giữ nguyên tệp trên đĩa và cho bấm `Esc` về màn hình chính.

### 2.3. Màn hình Quản lý alias — UC03 (`DUONG-04`)

Mở dạng screen riêng bằng `/alias` hoặc `F3`, đóng bằng `Esc`.

- Danh sách alias: duyệt bằng `↑`/`↓`, hiện `alias_name`, `command`, `description`. Nếu chưa có alias nào thì hiện thông báo danh sách trống kèm hướng dẫn bấm `N` để tạo mới.
- Phím thao tác trên danh sách: `N` tạo mới, `E` sửa, `D` xóa (xác nhận `Y`/`N`), `Enter` nạp lệnh sang màn hình chính ở trạng thái `REVIEW` (chụp `context` mới, kiểm tra safety và vẫn bắt buộc xác nhận `BR-01`).
- Form tạo/sửa (modal): gồm `alias_name`, `command`, `description` (tùy chọn).
  - Sai quy tắc `BR-05` hoặc lệnh rỗng: báo lỗi ngay trong form, giữ nguyên dữ liệu đang nhập.
  - Tạo thành công: cập nhật danh sách ngay và báo `Tạo alias thành công!` (`PA02 UC03`, `PA04 TC-07`).
  - Trùng tên alias: hiện hộp thoại `Tên alias này đã tồn tại. Bạn có muốn ghi đè lên câu lệnh cũ không?`. Bấm `Y` để ghi đè; bấm `N` hoặc `Esc` để hủy, giữ nguyên bản ghi cũ và đưa con trỏ về ô `alias_name` (`PA02 UC03 5a`, `PA04 TC-07`).
- Lỗi đọc/ghi tệp (`PA02 UC03 6a`, `PA04 TC-09`):
  - `aliases.json` sai cú pháp JSON: báo `Tệp aliases.json sai định dạng JSON.`, không treo app, giữ nguyên tệp cũ trên đĩa, bấm `Esc` về màn hình chính dùng tiếp.
  - Lỗi I/O khi lưu: hiện thông báo lỗi và giữ nguyên dữ liệu người dùng đang nhập trong form.

## 3. Contract giao tiếp giữa TUI và tầng service

TUI chỉ gọi qua tầng service, không tự tạo `HistoryStore` riêng và không đọc/ghi JSON trực tiếp. Khi ghép `HAO-04`, bỏ `Path(".ezcli_history.json")` khỏi `EZcliApp` (`BUG-01`).

### 3.1. `CommandService` (`HAO-04` — Hào)

- `prepare_command(prompt: str) -> PreparedCommand`: trả `PreparedCommand(generated, safety, context)`. Khi `HANH-02` xong, `safety` có đủ `level`, `reasons`, `matched_rules`.
- `explain_command(command: str) -> str`: trả phần giải thích tiếng Việt.
- `execute_prepared(prepared: PreparedCommand, *, confirmed: bool) -> ExecutionResult`: gọi `execute_command` với `cwd` từ `prepared.context` và ghi đúng một bản ghi vào `history.json` (kèm `explanation`, `context`, `matched_rules`, `stdout`, `stderr`, `exit_code`, `execution_duration_ms`). Không ghi khi hủy hoặc chưa xác nhận.
- Lỗi kết nối/timeout Ollama: phân biệt được với các lỗi LLM khác (bằng exception riêng hoặc thuộc tính lỗi) để TUI map sang câu tiếng Việt của `TC-04` thay vì dò chuỗi tiếng Anh.

### 3.2. `HistoryService` (`HA-04` — Hà)

- `list_entries() -> list[HistoryEntry]`: trả danh sách mới nhất trước; trả `[]` nếu tệp chưa tồn tại hoặc rỗng.
- `search_entries(query: str) -> list[HistoryEntry]`: tìm kiếm mờ theo `prompt` và `command`; `query` rỗng trả lại như `list_entries()`.
- `get_entry(history_id: str) -> HistoryEntry | None`: lấy chi tiết một bản ghi.
- Tệp hỏng JSON hoặc lỗi I/O: ném `StorageError`, không nuốt lỗi và không ghi đè tệp hiện có.

### 3.3. `AliasService` (`HANH-04` — Hạnh)

- `list_aliases() -> list[CommandAlias]`: trả danh sách alias; nếu `aliases.json` hỏng thì ném `StorageError` và giữ nguyên tệp (`TC-09`).
- `create_alias(alias_name: str, command: str, description: str = "", *, overwrite: bool = False) -> CommandAlias`: kiểm tra `BR-05` (ném `InvalidAliasError`), kiểm tra trùng tên (ném `AliasExistsError` khi `overwrite=False`), ghi atomic.
- `update_alias(alias_id: str, alias_name: str, command: str, description: str = "") -> CommandAlias`: sửa alias với cùng kiểm tra `BR-05` và trùng tên.
- `delete_alias(alias_id: str) -> None`: xóa alias theo `alias_id`.

## 4. Điểm cần nhóm chốt trước Phase 2

Các điểm này gắn với mục *Mâu thuẫn cần chốt* trong [matrix_check.md](matrix_check.md):

1. Giữ `[M]odify` bên cạnh 3 hành động trong PA04 (`Thực thi`, `Giải thích`, `Hủy`), sửa xong kiểm tra lại safety; `ConfirmScreen` nhận trực tiếp phím `Y`/`N` (`Esc`) để khớp `[Y/n]` trong `PA04 TC-01`.
2. Dùng một nguồn lịch sử duy nhất là `~/.local/share/ezcli/history.json` theo `PA04 TC-08`, bỏ `.ezcli_history.json` ở thư mục hiện tại.
3. Khi nạp lệnh cũ từ màn hình Lịch sử, đưa thẳng vào trạng thái `REVIEW` để `[M]` sửa hoặc `[E]` chạy lại qua safety check thay vì đổ lệnh Bash vào `#prompt` (vì `#prompt` gọi Ollama để sinh lệnh từ ngôn ngữ tự nhiên). Cần nhóm xác nhận khác biệt này so với câu chữ bước 7 của `PA02 UC02`.
4. Chốt bộ phím tắt `Ctrl+Q` (thoát), `F2` + `/history` (Lịch sử), `F3` + `/alias` (Alias).
