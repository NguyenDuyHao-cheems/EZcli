# Safety & Alias Contract — HANH-01

Baseline: commit `61ce5a0` trên nhánh `dev` (kế thừa contract `HAO-01`). Tài liệu này chốt thiết kế chi tiết cho `HANH-01` trước khi triển khai `HANH-02`, `HANH-03`, `HANH-04` và tích hợp với `HAO-04`, `HA-01..03`, `DUONG-02..04`.

## 1. Phạm vi và truy vết PA

- **Safety (`HANH-02`):** `PA01 FR-04`, `NFR-03`, `NFR-04`, `NFR-06`, `NFR-07`; `PA02 UC01 (6a, 6b)`, `BR-02`; `PA03 SafetyRule` & `HistoryRuleMatch`; `PA04 TC-03`, `TC-08`; `BUG-06`, `BUG-11`.
- **Alias (`HANH-03`, `HANH-04`):** `PA01 FR-08`, `NFR-06`, `NFR-07`, `NFR-08`; `PA02 UC03`, `BR-05`; `PA03 CommandAlias`; `PA04 TC-07`, `TC-09`.
- **Nguyên tắc kiểm thử an toàn (`PA01 §7.3`):** Mọi chuỗi lệnh trong catalog và fixture (`rm -rf /`, `mkfs.ext4`, `dd`, `shutdown`...) chỉ dùng làm input chuỗi cho bộ phân loại regex; tuyệt đối không chạy xuống `bash -c` hay `subprocess`.

## 2. Đường dẫn lưu trữ đề xuất (chuẩn XDG)

Theo đặc tả `PA03`, dữ liệu cấu hình đặt tại `~/.config/ezcli/` và dữ liệu nhật ký đặt tại `~/.local/share/ezcli/`:

| Tập tin | Thực thể | Vị trí đề xuất | Ghi chú đồng bộ |
| :--- | :--- | :--- | :--- |
| `config.json` | `SystemConfig` | `~/.config/ezcli/config.json` | Thuộc `HA-02` |
| `safety_rules.json` | `SafetyRule[]` | `~/.config/ezcli/safety_rules.json` | Chờ chốt đồng bộ với `HA-01` |
| `aliases.json` | `CommandAlias[]` | `~/.config/ezcli/aliases.json` | Chờ chốt đồng bộ với `HA-01` |
| `history.json` | `HistoryEntry[]` | `~/.local/share/ezcli/history.json` | Đã khớp `CommandService` và `PA04 TC-08` |
| `plugins.json` | `Plugin[]` | `~/.local/share/ezcli/plugins.json` | Phạm vi stretch (`HAO-05`) |

Khi chạy lần đầu và chưa có tệp trên đĩa:

- `safety_rules.json` khởi tạo từ danh mục 9 rule mặc định ở mục 3.2.
- `aliases.json` khởi tạo mảng rỗng `[]`.

## 3. Contract Safety (`HANH-02` & `HAO-04`)

### 3.1. Schema `SafetyRule` (`safety_rules.json`)

Mỗi phần tử trong `safety_rules.json` là một object JSON gồm đủ 7 trường `NOT NULL` theo `PA03`:

| Trường | Kiểu JSON | Ràng buộc |
| :--- | :--- | :--- |
| `rule_id` | `string` | UUID v4 cố định cho rule mặc định (không đổi giữa các lần chạy), duy nhất |
| `rule_name` | `string` | Duy nhất, khớp `^[a-z0-9_]+$`, tối đa 100 ký tự |
| `pattern` | `string` | Biểu thức regex Python `re` biên dịch hợp lệ |
| `level` | `string` | Thuộc `{"blocked", "warning"}` |
| `description` | `string` | Không rỗng; nội dung cảnh báo hoặc lý do chặn hiển thị cho người dùng |
| `is_enabled` | `boolean` | Mặc định `true`; mọi rule `blocked` mặc định luôn `true` và không cho tắt |
| `created_at` | `string` | ISO 8601 kèm múi giờ (ví dụ `"2026-11-20T08:00:00+07:00"`) |

Quy tắc đang được bản ghi trong `history.json` tham chiếu không được xóa cứng mà chỉ chuyển `is_enabled` sang `false` (chỉ áp dụng với rule không thuộc nhóm `blocked` mặc định).

### 3.2. Danh mục 9 rule mặc định

Toàn bộ rule mặc định dùng `created_at = "2026-11-20T08:00:00+07:00"` và `is_enabled = true`:

| `rule_id` | `rule_name` | `level` | `pattern` | `description` |
| :--- | :--- | :---: | :--- | :--- |
| `1a2b3c4d-1001-4a00-8b00-000000000001` | `block_rm_rf` | `blocked` | `\brm(?=\s)(?=[^;&\|\n]*\s(?:-[a-z]*r[a-z]*\|--recursive)(?=\s\|$\|[;&\|]))(?=[^;&\|\n]*\s(?:-[a-z]*f[a-z]*\|--force)(?=\s\|$\|[;&\|]))[^;&\|\n]+` | Lệnh xóa đệ quy cưỡng chế (`rm -rf`) có thể phá hủy dữ liệu hoặc hệ thống. |
| `1a2b3c4d-1002-4a00-8b00-000000000002` | `block_mkfs` | `blocked` | `\bmkfs(?:\.\w+)?\b` | Lệnh định dạng phân vùng (`mkfs`) sẽ xóa toàn bộ dữ liệu trên ổ đĩa. |
| `1a2b3c4d-1003-4a00-8b00-000000000003` | `block_device_overwrite` | `blocked` | `\bdd\s+[^;\n]*\bof=/dev/\|>\s*/dev/(?:sd[a-z]\d*\|nvme\d+n\d+(?:p\d+)?\|hd[a-z]\d*\|vd[a-z]\d*)\b` | Lệnh ghi trực tiếp vào thiết bị khối (`/dev/...`) có thể làm hỏng ổ đĩa. |
| `1a2b3c4d-1004-4a00-8b00-000000000004` | `block_system_power` | `blocked` | `\b(?:shutdown\|reboot\|poweroff)\b` | Lệnh tắt hoặc khởi động lại hệ thống không được phép chạy tự động qua EZcli. |
| `9b2d4e6f-1234-4abc-8def-102030405060` | `warn_sudo_privilege` | `warning` | `\bsudo\b` | Lệnh yêu cầu quyền quản trị cao (`sudo`). |
| `2b3c4d5e-2001-4a00-8b00-000000000001` | `warn_chmod_recursive` | `warning` | `\bchmod(?=\s)[^;&\|\n]*\s(?:(?-i:-[a-zA-Z]*R[a-zA-Z]*)\|--recursive)(?=\s\|$\|[;&\|])` | Thay đổi quyền truy cập đệ quy (`chmod -R`) có thể ảnh hưởng nhiều tệp tin. |
| `2b3c4d5e-2002-4a00-8b00-000000000002` | `warn_chmod_world_writable` | `warning` | `\bchmod\s+(?:-[^\s;]+\s+)*(?:0?777\|a\+rwx)\b` | Cấp toàn quyền đọc/ghi/thực thi (`chmod 777` / `a+rwx`) gây rủi ro bảo mật (`BUG-11`). |
| `2b3c4d5e-2003-4a00-8b00-000000000003` | `warn_chown_recursive` | `warning` | `\bchown(?=\s)[^;&\|\n]*\s(?:(?-i:-[a-zA-Z]*R[a-zA-Z]*)\|--recursive)(?=\s\|$\|[;&\|])` | Thay đổi chủ sở hữu đệ quy (`chown -R`) có thể ảnh hưởng nhiều tệp tin. |
| `2b3c4d5e-2004-4a00-8b00-000000000004` | `warn_sensitive_path_write` | `warning` | `>\s*/(?:etc\|usr\|boot\|proc\|sys)(?:/\|\s\|$)\|>\s*/dev/(?!null\b\|stdout\b\|stderr\b\|zero\b)\S+` | Lệnh ghi trực tiếp vào đường dẫn hệ thống nhạy cảm. |

### 3.3. Quy tắc đánh giá và phân loại

So khớp regex dùng cờ `re.IGNORECASE` trên `command.strip()` theo thứ tự sau:

1. **Lệnh rỗng (`command.strip() == ""`):** Trả về `SafetyLevel.BLOCKED`, `reasons=("Empty commands cannot be executed.",)`, `matched_rules=()`. (Ở tầng TUI, input rỗng bị bỏ qua trước khi vào pipeline theo `PA04 TC-10`.)
2. **Nhóm `blocked` trước:** Duyệt các rule có `is_enabled == True` và `level == "blocked"` theo thứ tự mảng. Gặp rule đầu tiên khớp thì **dừng ngay**, trả `SafetyLevel.BLOCKED` với đúng 1 phần tử trong `matched_rules` và `reasons=(rule.description,)` theo `PA03 §4.2.2`.
3. **Nhóm `warning` sau:** Duyệt toàn bộ rule có `is_enabled == True` và `level == "warning"` theo thứ tự mảng và gom tất cả rule khớp. Nếu có ít nhất 1 khớp thì trả `SafetyLevel.WARNING`, `reasons` và `matched_rules` giữ đúng thứ tự mảng.
4. **An toàn:** Nếu không khớp rule nào, trả `SafetyLevel.SAFE`, `reasons=()`, `matched_rules=()`.

Kiểm tra an toàn vẫn thực hiện **hai lần** ở cả `application` (khi sinh/hiển thị lệnh) và `execution` (ngay trước `bash -c`).

### 3.4. Domain models & Store interface cho `HANH-02` và `HAO-04`

```python
@dataclass(frozen=True)
class SafetyRule:
    rule_id: str
    rule_name: str
    pattern: str
    level: SafetyLevel  # chỉ "blocked" hoặc "warning"
    description: str
    is_enabled: bool
    created_at: datetime


@dataclass(frozen=True)
class RuleMatch:
    rule_id: str
    rule_name: str
    level: SafetyLevel
    description: str
    matched_text: str
    evaluated_at: datetime


@dataclass(frozen=True)
class SafetyResult:
    level: SafetyLevel
    reasons: tuple[str, ...] = ()
    matched_rules: tuple[RuleMatch, ...] = ()
```

- `SafetyResult.matched_rules` có giá trị mặc định `()` để giữ tương thích ngược với code và unit test hiện tại.
- Khi `HAO-04` tạo `HistoryEntry` để lưu `history.json`, mỗi `RuleMatch` được ánh xạ thành `HistoryRuleMatch` theo `PA03`: sinh `match_id` (UUID v4) và gán `history_id` của bản ghi cha cùng `rule_id`, `matched_text`, `evaluated_at`.
- `SafetyRuleStore` (triển khai ở `HANH-02`, dùng shared JSON helper từ `HA-02`):
  - `load() -> list[SafetyRule]`
  - `save(rules: Sequence[SafetyRule]) -> None`
  - `ensure_defaults() -> list[SafetyRule]`
- `check_command(command: str, rules: Sequence[SafetyRule] | None = None) -> SafetyResult`: nếu `rules is None`, nạp từ store/default; nếu truyền `rules` tường minh, đánh giá thuần trên danh sách đó để unit test cách ly hoàn toàn I/O.

## 4. Contract Alias (`HANH-03`, `HANH-04` & `DUONG-04`)

### 4.1. Schema `CommandAlias` (`aliases.json`)

Mỗi phần tử trong `aliases.json` là một object JSON gồm đủ 7 trường theo `PA03`:

| Trường | Kiểu JSON | Ràng buộc |
| :--- | :--- | :--- |
| `alias_id` | `string` | UUID v4, duy nhất, `NOT NULL` |
| `alias_name` | `string` | Duy nhất, dài 1–50 ký tự, khớp `^[a-zA-Z0-9_-]+$`, `NOT NULL` |
| `command` | `string` | Câu lệnh Bash đầy đủ, không rỗng sau `strip()`, `NOT NULL` |
| `description` | `string \| null` | Ghi chú công dụng (cho phép `null`) |
| `source_history_id` | `string \| null` | UUID v4 trỏ tới `HistoryEntry` nếu tạo từ lịch sử; `null` nếu tự tạo hoặc bản ghi lịch sử đã bị xóa |
| `created_at` | `string` | ISO 8601 kèm múi giờ, `NOT NULL` |
| `updated_at` | `string` | ISO 8601 kèm múi giờ, `updated_at >= created_at`, `NOT NULL` |

### 4.2. Quy tắc kiểm tra hợp lệ (`BR-05`)

Hàm `validate_alias_name(name: str, *, is_system_command: Callable[[str], bool] | None = None)` kiểm tra theo thứ tự:

1. `name` không rỗng và không chỉ gồm khoảng trắng (`EMPTY_ALIAS_NAME`).
2. Độ dài từ 1 đến 50 ký tự và khớp `^[a-zA-Z0-9_-]+$` (`INVALID_ALIAS_NAME`).
3. Không trùng danh sách lệnh Linux/Bash cơ bản cố định `RESERVED_LINUX_COMMANDS` (`RESERVED_COMMAND_NAME`):
   `alias`, `apt`, `awk`, `bash`, `cat`, `cd`, `chmod`, `chown`, `cp`, `curl`, `cut`, `dd`, `df`, `du`, `echo`, `env`, `exit`, `export`, `find`, `git`, `grep`, `head`, `history`, `kill`, `less`, `ln`, `ls`, `man`, `mkdir`, `mkfs`, `more`, `mount`, `mv`, `nano`, `passwd`, `ping`, `poweroff`, `ps`, `pwd`, `reboot`, `rm`, `rmdir`, `sed`, `sh`, `shutdown`, `sort`, `ssh`, `su`, `sudo`, `tail`, `tar`, `top`, `touch`, `umount`, `uname`, `uniq`, `vi`, `vim`, `wc`, `wget`, `which`, `whoami`, `xargs`.
4. Ngoài danh sách tĩnh, khi tạo alias hoặc đổi tên, mặc định kiểm tra runtime trên Linux: từ chối tên tìm thấy trên `PATH` hoặc được Bash nhận diện là builtin/keyword. Không áp dụng kiểm tra môi trường khi đọc alias cũ hoặc sửa trường khác. Nếu không thể chạy Bash để kiểm tra, báo lỗi rõ ràng thay vì bỏ qua. Có thể truyền `is_system_command` tường minh để cô lập unit test; cấu hình mặc định của service/store không bỏ qua bước runtime cho tên mới.
5. `command.strip()` không được rỗng (`EMPTY_ALIAS_COMMAND`).
6. Với `UC03`, kiểm tra cú pháp Bash bằng `bash -n -c` trước khi lưu; lệnh chỉ
   được phân tích, tuyệt đối không thực thi. Cú pháp sai trả
   `INVALID_ALIAS_COMMAND`; nếu không thể khởi chạy Bash thì báo lỗi rõ ràng,
   không bỏ qua bước kiểm tra.

### 4.3. Interface `AliasStore` (`HANH-03`) & `AliasService` (`HANH-04`)

**`AliasStore`** (dùng shared JSON atomic read/write của `HA-02`):

- `load() -> list[CommandAlias]`: nếu tệp chưa tồn tại, tạo `[]`; nếu JSON hỏng hoặc sai cấu trúc (`TC-09`), giữ nguyên tệp cũ trên đĩa và ném lỗi storage. Nếu `source_history_id` trỏ tới bản ghi không còn tồn tại, đặt trường này thành `null` và ghi sửa chữa nguyên tử theo D11.
- `save(aliases: Sequence[CommandAlias]) -> None`: xác thực BR-05 và khóa ngoại `source_history_id`; từ chối tham chiếu history không tồn tại. Ghi qua tệp tạm rồi thay thế nguyên tử; nếu lỗi I/O (`UC03 6a`), giữ nguyên tệp cũ và ném lỗi storage.
- `get_by_name(alias_name: str) -> CommandAlias | None`
- `upsert(alias: CommandAlias) -> CommandAlias`
- `insert_if_absent(alias: CommandAlias) -> bool`: chèn nguyên tử chỉ khi tên chưa
  tồn tại; nếu trùng tên, trả về `False` và không ghi tệp.
- `upsert_preserving_identity(alias: CommandAlias) -> CommandAlias`: lưu nguyên tử;
  khi tên trùng với bản ghi hiện có, giữ `alias_id` và `created_at` của bản ghi đó.
- `mutate_aliases(mutation: Callable[[list[CommandAlias]], list[CommandAlias]]) -> list[CommandAlias]`:
  áp dụng thao tác đọc-sửa-ghi dưới cùng khóa để không làm mất cập nhật đồng thời.
- `delete(alias_name: str) -> bool`
- `clear_source_history(history_id: str) -> int`: đặt `source_history_id = None` cho các alias trỏ tới bản ghi lịch sử vừa bị xóa (FIFO hoặc xóa tay), trả về số alias đã cập nhật.

Schema đọc kiểm tra định dạng, tính duy nhất, trường bắt buộc và danh sách lệnh cố định; kiểm tra runtime `PATH`/Bash builtins chỉ chạy khi tạo alias hoặc đổi tên. Nhờ vậy, alias cũ không thành lỗi schema khi môi trường có thêm lệnh hệ thống và các alias khác vẫn quản lý được. Từ chối một mutation (ví dụ tham chiếu history không hợp lệ hoặc xác nhận đã cũ) không tạo `aliases.json` nếu tệp chưa tồn tại.

**`AliasService`** (nghiệp vụ `UC03`):

- `list_aliases() -> list[CommandAlias]`
- `get_alias(alias_name: str) -> CommandAlias | None`
- `validate_alias_name(alias_name: str) -> str`
- `create_alias(alias_name: str, command: str, description: str | None = None, source_history_id: str | None = None, *, overwrite: bool = False, confirmation: AliasConfirmation | None = None) -> CommandAlias`
  - Khi `alias_name` đã tồn tại và `overwrite=False`: ném `AliasAlreadyExistsError` để TUI hiện hộp thoại hỏi ghi đè theo `UC03 5a` và `TC-07`. Nếu người dùng hủy, TUI không gọi lại với `overwrite=True` và tệp đĩa giữ nguyên.
  - `AliasAlreadyExistsError.confirmation` chứa snapshot nội dung đầy đủ của alias được hiển thị (gồm ID, tên, command, metadata và timestamp). Khi người dùng xác nhận, truyền snapshot này lại qua `confirmation`; service đối chiếu snapshot dưới khóa ghi. Nếu alias đã bị xóa/thay thế/chỉnh sửa trong lúc hộp thoại mở, kể cả khi ID và `updated_at` không đổi, ném `AliasConfirmationStaleError` và không ghi.
  - Khi `overwrite=True` với snapshot hợp lệ: giữ nguyên `alias_id` và `created_at` của alias cũ, chỉ cập nhật `command`, `description`, `source_history_id`, `updated_at`. Mốc `updated_at` được tạo trong vùng khóa và luôn lớn hơn phiên bản hiện tại.
- `update_alias(alias_id: str, *, alias_name: str | None = None, command: str | None = None, description: str | None = ..., overwrite: bool = False, confirmation: AliasConfirmation | None = None) -> CommandAlias`
  - Định danh bản ghi cần sửa bằng `alias_id`; các trường không truyền giữ nguyên. Truyền `description=None` để xóa mô tả.
  - Nếu đổi tên thành tên của alias khác và `overwrite=False`, ném `AliasAlreadyExistsError` và không ghi. Snapshot xác nhận gồm cả phiên bản alias nguồn và alias đích; khi `overwrite=True`, cả hai phải còn khớp ngay dưới khóa ghi trước khi thay alias đích bằng bản ghi đang sửa.
- `delete_alias(alias_id: str) -> None`; ném `AliasNotFoundError` nếu không tìm thấy.

### 4.4. Phân loại ngoại lệ cho TUI (`DUONG-04`)

- `AliasError(Exception)` (lớp cơ sở cho lỗi nghiệp vụ alias)
  - `AliasValidationError(AliasError)`: mang `code` (`EMPTY_ALIAS_NAME`, `INVALID_ALIAS_NAME`, `RESERVED_COMMAND_NAME`, `EMPTY_ALIAS_COMMAND`, `INVALID_ALIAS_COMMAND`, `BASH_UNAVAILABLE`, `BASH_VALIDATION_TIMEOUT`, `BASH_VALIDATION_FAILED`) và thông điệp tiếng Việt rõ ràng.
  - `AliasAlreadyExistsError(AliasError)`: mang `alias_name` và snapshot `confirmation` để TUI hỏi xác nhận đúng phiên bản đang hiển thị.
  - `AliasConfirmationStaleError(AliasError)`: xác nhận không còn khớp dữ liệu dưới khóa ghi; yêu cầu người dùng xem lại thay đổi.
  - `AliasNotFoundError(AliasError)`: khi sửa hoặc xóa alias không tồn tại.
- **Lỗi đọc/ghi tệp JSON hỏng hoặc lỗi quyền ghi (`TC-09`, `UC03 6a`):** Dùng chung lớp ngoại lệ storage với `HA-02` (ví dụ `StorageReadError` / `StorageWriteError` — chốt tên class cụ thể cùng `HA-01`/`HA-02`), giúp TUI giữ ứng dụng chạy tiếp và giữ nguyên tệp cũ trên đĩa.

## 5. Bộ fixture kiểm thử (`tests/fixtures/`)

- `tests/fixtures/safety_rules_default.json`: 9 rule mặc định đầy đủ 7 trường `PA03`.
- `tests/fixtures/safety_cases.json`: tập chuỗi kiểm thử an toàn (`safe`, `warning`, `blocked`, multi-warning, `/dev/null`, `chmod 777`, chuỗi rỗng).
- `tests/fixtures/aliases_valid.json`: các bản ghi `CommandAlias` hợp lệ theo `PA03` và `PA04 TC-07`.
- `tests/fixtures/aliases_malformed.json`: JSON bị cắt cụt thiếu ngoặc đóng đúng theo `PA04 TC-09`.
- `tests/fixtures/alias_validation_cases.json`: tập test ca hợp lệ/lỗi cho quy tắc `BR-05`.
- `tests/test_safety_alias_fixtures.py`: unit test tự động xác minh toàn bộ schema, regex và dữ liệu fixture.
