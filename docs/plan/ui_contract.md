# UI flow và contract — EZcli (DUONG-01)

Thiết kế màn hình, luồng trạng thái, phím tắt và contract giữa TUI với tầng service cho `DUONG-02`–`DUONG-04`, đối chiếu theo [PA02](../PA/PA02_Nhom09.md), [PA03](../PA/PA03_Nhom09.html), [PA04](../PA/PA04_Nhom09.md), [bug register issue](https://github.com/NguyenDuyHao-cheems/EZcli/issues/47) và baseline `HAO-01` trong [implement_plan.md](implement_plan.md).

## 1. Quy ước bàn phím

Mọi màn hình và modal đều điều khiển được bằng bàn phím, không cần dùng chuột. Khi focus ở ô nhập liệu (`#prompt`, ô lọc lịch sử, ô form alias), các phím chữ gõ bình thường, không kích hoạt phím tắt màn hình. Bỏ việc bắt phím `q` trong `PromptTextArea` và bỏ `Binding("q", priority=True)` (`BUG-05`).

| Phím | Phạm vi | Tác dụng |
|---|---|---|
| `Ctrl+Q` | Toàn ứng dụng | Thoát EZcli |
| `F2` (hoặc `/history` ở `IDLE`) | Màn hình chính (`IDLE`, `REVIEW`) | Mở màn hình Lịch sử (`UC02`) |
| `F3` (hoặc `/alias` ở `IDLE`) | Màn hình chính (`IDLE`, `REVIEW`) | Mở màn hình Quản lý alias (`UC03`) |
| `Esc` | Modal / màn hình phụ / `REVIEW` | Hủy thao tác hoặc quay lại màn hình trước |
| `Tab` / `Shift+Tab` | Form / modal / màn hình phụ | Chuyển focus giữa ô nhập, danh sách và nút |
| `↑` / `↓` | Danh sách / khung kết quả | Chọn dòng hoặc cuộn nội dung |
| `Enter` | Ô nhập / danh sách | Gửi prompt, xác nhận form hoặc nạp lệnh đang chọn |

- Ở trạng thái `REVIEW`: `E` thực thi, `M` sửa lệnh (cả `E` và `M` đều khóa khi `BLOCKED`), `D` giải thích, `A` hoặc `Esc` hủy.
- Trong hộp thoại xác nhận (`ConfirmScreen`, xác nhận ghi đè hoặc xóa alias): `Y` đồng ý, `N` hoặc `Esc` hủy. Nút bấm vẫn hiển thị nhưng không cần chuột.
- Khi đang có worker nền (`GENERATING`, `EXPLAINING`, `EXECUTING`): khóa `F2`, `F3`, `E`, `M`, `D` và không nhận lệnh mới. `Esc` (hoặc `A`) ở `GENERATING` và `EXPLAINING` hủy chờ trên UI về trạng thái trước (`IDLE` hoặc `REVIEW`) và tăng `request_id` để bỏ qua callback cũ; khi đang `EXECUTING` thì khóa luôn `Esc`/`A` chờ tiến trình con kết thúc hoặc hết timeout.

## 2. Luồng màn hình theo Use Case

### 2.1. Màn hình chính — UC01 (`DUONG-02`)

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> GENERATING: Enter (prompt hợp lệ)
    GENERATING --> IDLE: Lỗi Ollama / lỗi LLM (giữ prompt) / Esc
    GENERATING --> REVIEW: Trả về PreparedCommand
    REVIEW --> EXPLAINING: D
    EXPLAINING --> REVIEW: Hiện giải thích / lỗi / Esc
    REVIEW --> MODIFYING: M (chỉ SAFE / WARNING)
    MODIFYING --> REVIEW: Enter (re-check safety) / Esc
    REVIEW --> CONFIRMING: E (chỉ SAFE / WARNING)
    CONFIRMING --> REVIEW: N / Esc
    CONFIRMING --> EXECUTING: Y
    EXECUTING --> IDLE: Hiện kết quả và reset state
    REVIEW --> IDLE: A / Esc (hủy, không ghi history)
```

- Quản lý callback nền: mỗi yêu cầu `GENERATING`, `EXPLAINING`, `EXECUTING` gắn một `request_id` tăng dần (kèm `prepared.context.context_id` nếu đã có lệnh). Callback từ worker chỉ được cập nhật màn hình khi khớp `request_id` và lệnh hiện hành; callback của phiên cũ bị bỏ qua.
- `IDLE`: `#prompt` mở và nhận focus. Nhập rỗng hoặc toàn khoảng trắng rồi nhấn `Enter` thì bỏ qua, không gọi Ollama, không chạy Bash và không ghi lịch sử (`PA04 TC-10`). Các lệnh `/history`, `/alias`, `/plugin ...` xử lý trước khi gọi LLM.
- `GENERATING`: khóa `#prompt`, chạy `prepare_command` trên worker nền. Nếu mất kết nối hoặc quá thời gian chờ Ollama thì mở lại `#prompt`, giữ nguyên prompt vừa nhập và hiện đúng câu theo `PA04 TC-04` (`BUG-09`):
  `Không thể kết nối đến dịch vụ Ollama. Vui lòng kiểm tra tiến trình trên máy.`
- `REVIEW`: khóa `#prompt`. Khung kết quả hiện nhãn mức an toàn bằng chữ (`[SAFE]` xanh, `[WARNING]` vàng, `[BLOCKED]` đỏ), câu lệnh Bash, lý do trong `safety.reasons` (khi `WARNING` hoặc `BLOCKED`) và thư mục chụp từ `prepared.context` (`BUG-07`).
  - Với `BLOCKED`: vô hiệu hóa cả `[E]` và `[M]` trên thanh hành động, chỉ cho xem, `[D]` giải thích và `[A]`/`Esc` hủy (`PA02 UC01 6b`, `BR-02`). Nếu bấm `E`, chỉ báo `Lệnh bị chặn và không thể thực thi.` và không mở `ConfirmScreen` (`PA04 TC-03`).
- `EXPLAINING`: chạy `explain_command` trên worker nền, hiện giải thích tiếng Việt và gắn vào `prepared.generated.explanation` (`BUG-12`). Nếu lệnh đang `BLOCKED`, giữ kèm lý do bị chặn để khớp `PA04 TC-03`.
- `MODIFYING`: `ModifyScreen` chỉ mở cho lệnh `SAFE` hoặc `WARNING`, nạp sẵn lệnh hiện tại và focus vào ô sửa. Khi lưu, gọi `update_prepared_command` (từ chối lệnh rỗng, giữ `prepared.context`, chạy lại safety check và xóa `explanation` cũ nếu lệnh đã đổi).
- `CONFIRMING`: `ConfirmScreen` hiện câu lệnh và mức an toàn; nếu `WARNING` thì nhấn mạnh cảnh báo kèm `safety.reasons` (`PA02 UC01 6a`). Bấm `N` hoặc `Esc` quay về `REVIEW` giữ nguyên `prepared.context`, không chạy lệnh và không ghi lịch sử (`BR-01`); muốn hủy hẳn về `IDLE` thì bấm tiếp `A` hoặc `Esc`. Tiêu chí kiểm thử hủy tại `ConfirmScreen` tách riêng với `PA04 TC-02` (vốn test hủy từ màn hình xem lệnh).
- `EXECUTING` → `IDLE`: chạy `execute_prepared` trên worker nền (`BUG-10`). Chạy xong thì luôn hiển thị `status`, `exit_code`, `stdout`, `stderr` từ `ExecutionOutcome.result`, đặt `_prepared = None`, mở khóa và trả focus về `#prompt`. Nếu `ExecutionOutcome.history_error` khác `None`, hiện thêm cảnh báo không lưu được lịch sử mà không che mất kết quả chạy (`BUG-04`, `NFR-07`). Giao diện MVP không mở phím thử lưu lại; nếu bổ sung thao tác ghi lại về sau thì chỉ gọi `record_outcome(prepared, result)` trên kết quả sẵn có, không chạy Bash lần hai.

### 2.2. Màn hình Lịch sử — UC02 (`DUONG-03`)

Mở dạng screen riêng bằng `/history` hoặc `F2`, đóng bằng `Esc`. Dùng `Tab` (hoặc `↓` từ ô lọc) để chuyển focus qua lại giữa ô lọc và danh sách.

- Bố cục: ô lọc từ khóa (`Input`) ở trên, danh sách bản ghi ở giữa (mới nhất trước, hiện đủ thời gian, trạng thái thực thi `status`, mức an toàn `safety_level`, prompt, câu lệnh và `exit_code` theo `PA04 TC-05`), khung chi tiết bản ghi đang chọn ở dưới (`stdout`, `stderr`, `exit_code`, `working_directory`).
- Khi lịch sử rỗng (`PA02 UC02 2a`, `PA04 TC-05`): hiện `Chưa có lịch sử thao tác nào được ghi nhận.`, không báo lỗi.
- Lọc mờ (`PA04 TC-06`): gõ vào ô lọc sẽ lọc theo `prompt` và `command`. Không có bản ghi khớp thì báo `Không tìm thấy bản ghi lịch sử phù hợp.`; xóa hết từ khóa thì hiện lại đủ danh sách ban đầu.
- Nạp lại lệnh: nhấn `Enter` trên một bản ghi để đóng màn hình Lịch sử, tăng `request_id` và gọi `prepare_existing_command(entry.command, prompt=entry.prompt)` đưa sang `REVIEW` ở màn hình chính (chụp `context` mới, kiểm tra lại safety và vẫn qua `ConfirmScreen` trước khi chạy, không gọi lại Ollama). Nếu bấm `Esc` đóng màn hình mà không chọn bản ghi nào thì giữ nguyên trạng thái `IDLE` hoặc `REVIEW` trước đó.
- Lỗi đọc tệp (`NFR-07`): nếu `history.json` sai JSON hoặc lỗi quyền đọc, hiện thông báo lỗi rõ ràng, giữ nguyên tệp trên đĩa và cho bấm `Esc` về màn hình chính.

### 2.3. Màn hình Quản lý alias — UC03 (`DUONG-04`)

Mở dạng screen riêng bằng `/alias` hoặc `F3`, đóng bằng `Esc`.

- Danh sách alias: duyệt bằng `↑`/`↓`, hiện `alias_name`, `command`, `description`. Nếu chưa có alias nào thì hiện thông báo danh sách trống và hướng dẫn bấm `N` để tạo mới.
- Phím thao tác trên danh sách: `N` tạo mới, `E` sửa, `D` xóa (xác nhận `Y`/`N`), `Enter` tăng `request_id` và gọi `prepare_existing_command(alias.command, prompt=f"alias:{alias.alias_name}")` để đưa sang `REVIEW` ở màn hình chính (chụp `context` mới, kiểm tra safety và vẫn bắt buộc xác nhận `BR-01`). Bấm `Esc` đóng màn hình sẽ giữ nguyên trạng thái `IDLE` hoặc `REVIEW` trước đó.
- Form tạo/sửa (modal): gồm `alias_name`, `command`, `description` (tùy chọn).
  - Kiểm tra hợp lệ trước khi lưu (`PA02 UC03` bước 5): kiểm tra tên theo `BR-05` (danh sách tĩnh, lệnh trên `PATH` và Bash builtins/keywords ở runtime) và kiểm tra cú pháp câu lệnh Bash (không rỗng, hợp lệ cú pháp). Nếu sai thì báo lỗi ngay trong form và giữ nguyên dữ liệu đang nhập.
  - Lưu thành công: cập nhật danh sách ngay và báo `Tạo alias thành công!` khi tạo mới (hoặc thông báo cập nhật/xóa tương ứng; `PA02 UC03`, `PA04 TC-07`).
  - Trùng tên alias (khi tạo mới hoặc đổi tên sang một alias khác đang tồn tại): hiện hộp thoại `Tên alias này đã tồn tại. Bạn có muốn ghi đè lên câu lệnh cũ không?`. Khi hỏi service, giữ `AliasAlreadyExistsError.confirmation` (snapshot toàn bộ nội dung alias đích và, khi đổi tên, alias nguồn); bấm `Y` gọi lại với `overwrite=True` và snapshot đó, bấm `N` hoặc `Esc` hủy và giữ nguyên dữ liệu form. Nếu service báo `AliasConfirmationStaleError`, không ghi đè; tải lại/xem phiên bản hiện tại và yêu cầu xác nhận lại (`PA02 UC03 5a`, `PA04 TC-07`).
- Lỗi đọc/ghi tệp (`PA02 UC03 6a`, `PA04 TC-09`):
  - `aliases.json` sai cú pháp JSON: báo `Tệp aliases.json sai định dạng JSON.`, không treo app, giữ nguyên tệp cũ trên đĩa, bấm `Esc` về màn hình chính dùng tiếp.
  - Lỗi I/O khi lưu: hiện thông báo lỗi và giữ nguyên dữ liệu người dùng đang nhập trong form.

## 3. Contract giao tiếp giữa TUI và tầng service

TUI chỉ gọi qua tầng service, không tự tạo `HistoryStore` riêng và không đọc/ghi JSON trực tiếp. Khi ghép `HAO-04`, bỏ `Path(".ezcli_history.json")` khỏi `EZcliApp` (`BUG-01`).

### 3.1. `CommandService` (`HAO-04` — Hào)

- `prepare_command(prompt: str) -> PreparedCommand`: gọi Ollama sinh lệnh, chụp `EnvironmentContext`, kiểm tra safety và trả `PreparedCommand(generated, safety, context)`. Khi `HANH-02` xong, `safety` có đủ `level`, `reasons`, `matched_rules`.
- `prepare_existing_command(command: str, *, prompt: str) -> PreparedCommand`: tạo `PreparedCommand` cho lệnh có sẵn (nạp từ History dùng `prompt` gốc, nạp từ Alias dùng `f"alias:{alias_name}"`), không gọi Ollama, chụp `EnvironmentContext` mới và kiểm tra lại safety.
- `update_prepared_command(prepared: PreparedCommand, command: str) -> PreparedCommand`: cập nhật lệnh sau bước `Modify`, giữ nguyên `prepared.context`, kiểm tra lại safety và xóa `explanation` cũ nếu lệnh thay đổi (ném `ValueError` nếu lệnh rỗng). Các luồng `Modify`, nạp từ History và nạp từ Alias đều phải có test xác minh đánh giá lại safety (chặn nếu `BLOCKED`) và bắt buộc qua xác nhận trước khi thực thi.
- `explain_command(command: str) -> str`: trả phần giải thích tiếng Việt.
- `ExecutionOutcome(result: ExecutionResult, history_error: str | None = None)`: kiểu trả về của `execute_prepared(prepared: PreparedCommand, *, confirmed: bool) -> ExecutionOutcome`. Chạy `execute_command` với `cwd` từ `prepared.context` và lưu đúng một bản ghi vào `history.json` (kèm `explanation`, `context`, `matched_rules`, `stdout`, `stderr`, `exit_code`, `execution_duration_ms`). Không ghi khi hủy hoặc chưa xác nhận. Nếu lưu lỗi, vẫn trả `result` đầy đủ kèm `history_error` thay vì ném mất kết quả; cung cấp `record_outcome(prepared: PreparedCommand, result: ExecutionResult) -> None` nếu cần thử ghi lại mà không chạy Bash lần hai.
- Lỗi kết nối/timeout Ollama: phân biệt được với các lỗi LLM khác (bằng exception riêng hoặc thuộc tính lỗi) để TUI hiện đúng câu tiếng Việt của `TC-04` mà không dò chuỗi tiếng Anh.

### 3.2. `HistoryService` (`HA-04` — Hà)

- `list_entries() -> list[HistoryRecord]`: trả danh sách mới nhất trước; trả `[]` nếu tệp chưa tồn tại hoặc rỗng.
- `search_entries(query: str, *, ranked: bool = True) -> list[HistoryRecord]`: tìm kiếm mờ theo `prompt` và `command`; `query` rỗng trả lại như `list_entries()`. `ranked=True` ưu tiên mức khớp, `ranked=False` giữ thứ tự mới nhất trước.
- `get_entry(history_id: str) -> HistoryRecord | None`: lấy bản ghi đầy đủ theo ID, gồm thông tin thực thi và context cho màn hình chi tiết hoặc nạp lại lệnh.
- Khi caller chỉ cần trường cũ của domain `HistoryEntry`, dùng `record_to_entry(record)`.
- Tệp hỏng JSON hoặc lỗi I/O: ném `StorageError`, không nuốt lỗi và không ghi đè tệp hiện có.

### 3.3. `AliasService` (`HANH-04` — Hạnh)

- `list_aliases() -> list[CommandAlias]`: trả danh sách alias; nếu `aliases.json` hỏng thì ném `StorageError` và giữ nguyên tệp (`TC-09`).
- `create_alias(alias_name: str, command: str, description: str | None = None, source_history_id: str | None = None, *, overwrite: bool = False, confirmation: AliasConfirmation | None = None) -> CommandAlias`: kiểm tra tên theo `BR-05` và cú pháp bằng `bash -n -c` (chỉ phân tích, không thực thi); kiểm tra trùng tên và yêu cầu snapshot xác nhận còn mới trước khi ghi atomic.
- `update_alias(alias_id: str, *, alias_name: str | None = None, command: str | None = None, description: str | None = ..., overwrite: bool = False, confirmation: AliasConfirmation | None = None) -> CommandAlias`: định danh bản ghi bằng ID; trường bỏ qua giữ nguyên, truyền `description=None` để xóa mô tả. Kiểm tra BR-05 và cú pháp Bash khi có command mới. Nếu đổi tên trùng alias khác, mặc định ném `AliasAlreadyExistsError`; xác nhận ghi đè đối chiếu phiên bản cả alias nguồn và đích dưới khóa.
- `delete_alias(alias_id: str) -> None`: xóa alias theo `alias_id`, ném `AliasNotFoundError` nếu không tồn tại.
- Service dùng `AliasValidationError`, `AliasAlreadyExistsError`, `AliasNotFoundError` (đều kế thừa `AliasError`); lỗi storage tiếp tục truyền lên dưới dạng `StorageError`.
- Khi người dùng hủy hộp thoại ghi đè (`N`/`Esc`), UI không gọi lại service với `overwrite=True`; bản ghi cũ không đổi. Lỗi Bash đầu vào/khởi chạy là `AliasValidationError`, nên UI giữ nội dung form và hiển thị thông báo thay vì thoát.

## 4. Điểm cần nhóm chốt trước Phase 2

Các điểm này gắn với mục *Mâu thuẫn cần chốt* trong [PA matrix issue](https://github.com/NguyenDuyHao-cheems/EZcli/issues/46#mâu-thuẫn-cần-chốt) (trạng thái hiện tại: **chờ Hào, Hà, Hạnh xác nhận trên PR #17**):

1. Hủy tại `ConfirmScreen` (`N`/`Esc`) quay về `REVIEW` thay vì kết thúc về `IDLE` như `PA02 UC01 8b`, để khớp test hiện có của `HAO-03` và cho người dùng xem giải thích hoặc sửa lệnh trước khi quyết định hủy hẳn; có test riêng cho nhánh hủy này bên cạnh `PA04 TC-02`.
2. Giữ `[M]odify` cho `SAFE`/`WARNING` bên cạnh 3 hành động trong PA04 (`Thực thi`, `Giải thích`, `Hủy`), còn `BLOCKED` khóa cả `[E]` và `[M]` đúng theo `PA02 UC01 6b`; `ConfirmScreen` nhận trực tiếp phím `Y`/`N` (`Esc`) để khớp `[Y/n]` trong `PA04 TC-01`.
3. Dùng một nguồn lịch sử duy nhất là `~/.local/share/ezcli/history.json` theo `PA04 TC-08`, bỏ `.ezcli_history.json` ở thư mục hiện tại.
4. Nạp lệnh cũ từ History và Alias đều đi qua `prepare_existing_command` vào `REVIEW` (kiểm tra lại safety và xác nhận trước khi chạy, gắn `prompt` gốc với History và `alias:<tên>` với Alias) thay vì đổ câu lệnh Bash vào `#prompt` như câu chữ bước 7 của `PA02 UC02`.
5. Chốt chữ ký các service ở Mục 3 (`ExecutionOutcome`, `prepare_existing_command`, `update_prepared_command`, `update_alias(..., overwrite=...)`, lỗi kết nối Ollama) và bộ phím tắt `Ctrl+Q`, `F2`/`/history`, `F3`/`/alias`.

## 5. Kiểm thử E2E và demo (`DUONG-05`)

- Bộ kiểm thử E2E/regression UI offline (`TC-01`, `TC-02`, `TC-04`, `TC-10` và luồng ghép `UC01`–`UC03` với `Bash` thật, `OllamaClient` patch `urlopen`): `tests/test_e2e_uc01.py`.
- Kịch bản demo bàn phím cho toàn bộ luồng `UC01`–`UC03`: [demo_script.md](demo_script.md).
