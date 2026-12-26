# HA-01 — Storage contract (JSON) cho EZcli

## 1. Đường dẫn

| Thư mục | Tệp | Lý do |
|---|---|---|
| Config dir | `config.json`, `safety_rules.json`, `aliases.json` | Cài đặt, rule và alias do người dùng cấu hình/chỉnh sửa |
| Data dir | `history.json`, `plugins.json` | Dữ liệu phát sinh khi dùng và trạng thái cài đặt |

- **D1 đã chốt:** nhóm chọn ánh xạ của `safety_alias_contract.md` §2 (bảng trên). Code nằm ở bảng `FILE_LOCATIONS` trong `ezcli/storage/paths.py`, có test khóa ánh xạ.
- Config dir = `$XDG_CONFIG_HOME/ezcli` nếu đặt, ngược lại `~/.config/ezcli`. Data dir = `$XDG_DATA_HOME/ezcli`, ngược lại `~/.local/share/ezcli`. **[đề xuất]**
- Hai biến `EZCLI_CONFIG_DIR` và `EZCLI_DATA_DIR` ghi đè hai thư mục trên. Test dùng chúng trỏ vào thư mục tạm, không bao giờ chạm vào thư mục thật. **[đề xuất]**
- Thư mục được tạo khi cần với quyền `0700`, tệp `0600`, vì `history.json` chứa stdout/stderr có thể nhạy cảm. **[đề xuất]**
- Mọi module truy cập tệp chỉ qua `JsonStore` (HA-02). Không module nào khác gọi `open()` trực tiếp. **[PA03 §3.2]**

## 2. Schema v1

| Tệp | Trường | Ràng buộc chính |
|---|---|---|
| `config.json` | 9 | `confirm_execution` luôn `true`; timeout 5..120; temperature 0.0..1.0; shell ∈ {bash, zsh, sh}; `max_history_entries` 1..1000; `config_id` giữ nguyên khi sửa |
| `history.json` | 14 + `context` + `matched_rules` | Xem §2.1 |
| `safety_rules.json` | 7 | `rule_name` duy nhất, không khoảng trắng; regex hợp lệ; level ∈ {warning, blocked}; rule đã được history tham chiếu chỉ tắt `is_enabled`, không xóa; rule chặn mặc định luôn `is_enabled=true` (store nhận danh sách rule mặc định từ catalog của HANH-01, xem D12) |
| `aliases.json` | 7 | `alias_name` duy nhất, `^[a-zA-Z0-9_-]{1,50}$` khớp **toàn chuỗi** (dùng `fullmatch`; không chấp nhận `"abc\n"`); `updated_at ≥ created_at`; `command` không rỗng |
| `plugins.json` | 8 | `name` duy nhất, chữ thường không khoảng trắng; `installed_at` null nếu chưa cài hoặc cài ngoài EZcli; `is_installed=false` ⇒ `installed_at=null` |

### 2.1 Bất biến của `history.json`

Giữ đúng chỗ PA03 viết "phải/chỉ":

1. Thứ tự mảng là thứ tự ghi: cũ ở đầu, mới ở cuối. "Mới nhất trước" là việc của service/UI (HA-04), không sắp xếp lại trong tệp.
2. `context.context_id == context_id`; mỗi `matched_rules[i].history_id == history_id`.
3. `history_id`, `context_id`, `match_id` duy nhất trong tệp.
4. `command` một dòng; `prompt`, `command`, `model_name` không rỗng; `explanation` và `git_branch` cho phép null.
5. `status` ∈ {pending, cancelled, blocked} ⇒ `exit_code`, `stdout`, `stderr`, `execution_duration_ms` **đều null**.
6. `status = success` ⇒ `exit_code = 0`, `stdout`/`stderr` là string (cho phép `""`), duration ≥ 0.
7. `safety_level = blocked` ⇒ `status = blocked` và `matched_rules` có **đúng 1** phần tử. `safety_level = safe` ⇒ `matched_rules = []`. `warning` **không** bị ép phải có hay không có match (PA03 chỉ ràng buộc hai mức kia).
8. `exit_code` ∈ 0..255 hoặc số âm (mã tín hiệu).
9. FIFO: khi số bản ghi vượt `max_history_entries` thì bỏ phần tử đầu mảng; xóa một bản ghi xóa luôn `context` và `matched_rules` lồng trong nó.

### 2.2 Ghi thời gian

Đọc chấp nhận mọi ISO 8601 có múi giờ. Ghi dùng `datetime.now().astimezone().isoformat(timespec="milliseconds")`. Hai bản ghi cùng mili-giây thì thứ tự trong mảng quyết định. **[đề xuất]**

## 3. Quy ước đọc/ghi (JsonStore)

**Định dạng.** `json.dumps(ensure_ascii=False, indent=2)` cộng một dòng trống cuối tệp, để tiếng Việt đọc được và diff gọn. **[đề xuất]**

**Ghi nguyên tử** [PA03: "ghi qua tệp tạm"]: ghi vào tệp tạm `.<tên>.<ngẫu nhiên>.tmp` cùng thư mục (`mkstemp`, tên duy nhất để hai tiến trình không đè tệp tạm của nhau) → `flush` + `fsync` → `os.replace()` sang tên thật. Lỗi ở bất kỳ bước nào thì xóa tệp tạm và để nguyên tệp cũ. Không bao giờ ghi trực tiếp đè lên tệp thật.

**Thứ tự một lần lưu** [PA03: "kiểm tra trùng PK, kiểm tra FK, rồi ghi"]:

1. Validate toàn bộ dữ liệu mới theo §2 (kể cả trùng PK/tên duy nhất).
2. Kiểm tra FK liên tệp (§3.1).
3. Ghi nguyên tử.

Dữ liệu không hợp lệ thì không chạm vào đĩa.

**Read-modify-write.** `JsonStore.update(path, fn, default_factory=..., validate=...)` (đọc → áp `fn` → validate → ghi); `fn` phải **trả về** giá trị mới và có thể ném `SchemaViolation` để từ chối (được đổi thành `StorageValidationError`). **[đề xuất]** Chưa có khóa tiến trình (D5 chưa chốt): hai phiên cùng ghi là last-write-wins.

### 3.1 FK liên tệp

| Khóa | Kiểm tra khi |
|---|---|
| `history.config_id → config.config_id` | ghi history |
| `matched_rules[].rule_id → safety_rules.rule_id` | ghi history |
| `aliases.source_history_id → history.history_id` (null được) | ghi alias |

Ngược chiều: FIFO xóa bản ghi history mà alias đang trỏ tới thì `source_history_id` phải thành `null` [PA03]. Vì đó là ghi vào hai tệp mà không có giao dịch, xem D11.

## 4. Khởi tạo lần đầu [PA03]

| Tệp | Khi chưa tồn tại |
|---|---|
| `history.json`, `aliases.json` | tạo `[]` |
| `config.json` | tạo cấu hình mặc định (`config_id` = UUID v4 mới, `qwen2.5-coder:3b`, `http://localhost:11434`, 30 s, 0.2, `bash`, `true`, 1000) |
| `safety_rules.json` | nạp danh mục mặc định của Hạnh (HANH-01) |
| `plugins.json` | nạp danh sách mặc định (stretch FR11) |

Chỉ tạo khi tệp **không tồn tại**. Tệp tồn tại mà rỗng (0 byte) hoặc hỏng là lỗi `E_JSON_MALFORMED`, không bao giờ âm thầm khởi tạo lại.

## 5. Lỗi

[PA03 §3.2] Tầng dữ liệu chỉ trả lỗi thô; chuyển thành thông báo tiếng Việt là việc của Bộ xử lý lỗi. Vì vậy `JsonStore` ném `StorageError(code, path, detail)`, không chứa câu chữ cho người dùng.

| `code` | Khi nào | Ảnh hưởng tới tệp |
|---|---|---|
| `E_JSON_MALFORMED` | Sai cú pháp JSON, hoặc tệp 0 byte | Giữ nguyên |
| `E_SHAPE` | Gốc sai kiểu (object ↔ mảng) | Giữ nguyên |
| `E_SCHEMA_INVALID` | Thiếu trường, sai kiểu/enum/khoảng giá trị, vi phạm bất biến §2.1 | Giữ nguyên |
| `E_DUPLICATE_PK` | Trùng khóa chính | Giữ nguyên |
| `E_UNIQUE_VIOLATION` | Trùng `alias_name`, `rule_name`, `plugin.name` | Giữ nguyên |
| `E_FK_MISSING` | Khóa ngoại không tồn tại | Giữ nguyên |
| `E_PERMISSION_DENIED` | Thiếu quyền đọc/ghi (`PermissionError`) | Giữ nguyên |
| `E_IO` | Lỗi I/O khác (đầy đĩa, mất thư mục) | Giữ nguyên; xóa tệp tạm |
| `E_WRITE_BLOCKED_CORRUPT` | Ghi vào tệp mà lần đọc gần nhất báo hỏng | Giữ nguyên (D4) |

**Lớp ngoại lệ (HA-02).** Mọi lớp kế thừa `StorageError(code, path, detail)`; TUI chỉ cần bắt `StorageError`, store nào cần phân biệt thì bắt lớp con:

| Lớp | Mã |
|---|---|
| `StorageReadError` | `E_JSON_MALFORMED`, `E_SHAPE` khi đọc; `E_PERMISSION_DENIED`, `E_IO` khi đọc |
| `StorageWriteError` | `E_PERMISSION_DENIED`, `E_IO` khi ghi; `E_WRITE_BLOCKED_CORRUPT` |
| `StorageValidationError` | `E_SCHEMA_INVALID`, `E_DUPLICATE_PK`, `E_UNIQUE_VIOLATION`, `E_FK_MISSING`; `E_SHAPE` khi ghi; dữ liệu không serialize được |

Tên `StorageReadError`/`StorageWriteError` khớp đề xuất trong `safety_alias_contract.md` §4.4; `StorageError` khớp `ui_contract.md`. Hành vi đã chốt trong code:

- `E_WRITE_BLOCKED_CORRUPT` chỉ phát sinh khi gọi `write()` trực tiếp sau một lần đọc báo hỏng. `update()` luôn đọc lại tệp trước, nên báo lại đúng lỗi đọc gốc (nhiều thông tin hơn).
- Chỉ lỗi **nội dung** (malformed, shape, schema, trùng, FK) mới chặn ghi. Lỗi I/O hoặc quyền khi đọc là tạm thời và không khóa tệp.
- Khi người dùng sửa tệp tay và lần đọc kế tiếp thành công, việc chặn ghi được gỡ.
- Đọc chấp nhận BOM UTF-8 (Notepad trên Windows hay thêm); ghi không bao giờ thêm BOM. `NaN`/`Infinity` bị coi là JSON hỏng khi đọc và bị từ chối khi ghi.
- Tệp được ghi ở dạng nhị phân với `\n`, nên không bị đổi thành CRLF trên Windows.


## 6. Migration

1. **Chuẩn hóa additive và idempotent.** Trường nullable bị thiếu được thêm với giá trị `null` (`explanation`, `context.git_branch`); `matched_rules` thiếu thành `[]`. Trường lạ được **giữ nguyên**; không xóa, không đổi tên.
2. **Không bịa dữ liệu bắt buộc.** Thiếu trường không-null (vd. `prompt`, `context`, `timestamp`) là `E_SCHEMA_INVALID`, không tự điền.
3. **Chạy khi đọc, trong bộ nhớ.** Bản migrate chỉ ghi xuống đĩa ở lần lưu bình thường kế tiếp. Trước lần ghi đầu tiên có thay đổi do migrate, sao chép tệp gốc thành `<tên>.pre-migration` (một bản, không ghi đè bản đã có). HA-02 đã có `JsonStore.backup_once(path)` cho việc này; HA-03 gọi nó.
4. **Strict theo tệp.** Một bản ghi không hợp lệ làm cả tệp báo `E_SCHEMA_INVALID` kèm chỉ số bản ghi; không tự bỏ bản ghi (tránh mất dữ liệu âm thầm). Xem D6.
5. **Khi cần đổi schema phá vỡ** (sau 26/12) thì mới thêm cơ chế phiên bản (vd. tệp `meta.json`); ngoài phạm vi HA-01.

**Định dạng cũ (đã đối chiếu với `history/__init__.py` trên `dev`).** Store cũ ghi mảng các object 6 trường `prompt`, `command`, `timestamp`, `safety`, `status`, `exit_code` (ISO 8601 có múi giờ; `safety` thay cho `safety_level`), mặc định vào `.ezcli_history.json` ở thư mục làm việc, ghi trực tiếp (không nguyên tử) và `load()` ném lỗi thô khi JSON hỏng. Thiếu `history_id`, `context_id`, `config_id`, `model_name`, `explanation`, `stdout`, `stderr`, `execution_duration_ms`, `context` và `matched_rules`, nên theo mục 2 ở trên **không thể** nhập sang schema PA03 mà không bịa dữ liệu: `HistoryStore` mới báo `E_SCHEMA_INVALID` và để nguyên tệp (fixture `migration/history_legacy_v0_domain_entry.json` là đầu ra thật của store cũ).

## 7. Ranh giới trách nhiệm

| Việc | Thuộc về |
|---|---|
| Đọc/ghi nguyên tử, validate schema, trùng PK/tên, FK, mã lỗi | `JsonStore` + store của từng tệp (HA-02/03, HANH-02/03) |
| FIFO 1000, serialize/migrate history | HistoryStore (HA-03) |
| Sắp xếp mới nhất trước, fuzzy search, chi tiết, nạp lại | History service (HA-04) |
| Danh sách rule chặn mặc định (D12), alias trùng lệnh Linux có sẵn (PA03 BR05), hỏi xác nhận ghi đè | AliasService/AliasStore (HANH-03/04), xem D7 |
| Dựng `HistoryEntry` từ context + kết quả + safety, lưu đúng một lần | CommandService (HAO-04) |
| Thông báo tiếng Việt từ `StorageError` | Bộ xử lý lỗi / UI |

## 8. Fixtures và cách kiểm chứng

```
fixtures/storage/
  valid/        config, history (7 bản ghi), aliases (3), safety_rules (4), plugins (3)
  invalid/      41 tệp + manifest.json (tệp → loại, mã lỗi kỳ vọng, ghi chú)
  migration/    history_legacy_missing_optional.json  → .expected.json
validate_fixtures.py   validator tham chiếu, không phụ thuộc thư viện ngoài
```

`valid/history.json` phủ đủ: safe/success, warning/success, **blocked** (4 trường null, 1 match), warning/**cancelled**, warning/success không có match, safe/**failed** (`explanation` và `git_branch` null, prompt không dấu để thử fuzzy search), **pending**. Có prompt tiếng Việt có dấu và không dấu cho HA-04.

`valid/safety_rules.json` chỉ là fixture về **hình dạng** để FK có chỗ trỏ tới; danh mục rule thật là của HANH-01.

Chạy: `python tests/validate_fixtures.py` từ thư mục gốc repo. Kết quả hiện tại: **51/51 đạt** (5 tệp valid, 2 kiểm tra FK, 41 tệp invalid cho đúng mã lỗi kỳ vọng, 3 kiểm tra migration). Với mỗi tệp invalid, tôi đã xem lại thông báo lỗi để chắc nó vỡ đúng lý do định kiểm, không vỡ vì lý do khác.

Fixture **FIFO 1000** không commit tệp 1000 bản ghi; HA-03 sinh trong test bằng hàm dựng `HistoryEntry` hợp lệ rồi thêm 1001 bản ghi.

Tích hợp TC-05/06/08 (HA-05): `tests/test_history_integration.py` chạy luồng thật (LLM giả, Bash thật) qua `history.json` và màn hình Lịch sử. Ca `$SHELL` không đặt kiểm tra ngữ cảnh dự phòng `/bin/bash` và schema của bản ghi trên đĩa (D13 §9).

Chưa phủ: lỗi quyền đọc/ghi và lỗi I/O (cần thư mục tạm có `chmod` trong test HA-02, không biểu diễn được bằng tệp tĩnh). Riêng quyền đọc của `HistoryService` đã có test ở HA-04.

## 9. Cần thống nhất (DoD của HA-01)

| # | Câu hỏi | Đề xuất của Hà | Người chốt |
|---|---|---|---|
| D1 | Ánh xạ tệp ↔ thư mục (§1) | **Đã chốt:** theo `safety_alias_contract.md` §2 (alias ở config dir, plugins ở data dir) | Cả nhóm |
| D2 | Lệnh bị timeout biểu diễn thế nào? PA03 chỉ có 5 status; timeout không phải "chưa chạy" | `status=failed`, `exit_code=124`, `stderr` ghi lý do, duration = thời gian đã chờ | Hào (HAO-03) |
| D3 | Có ghi bản ghi `pending` không? HAO-04 yêu cầu "lưu đúng một lần" | Service không ghi `pending`; schema vẫn cho phép để không lệch PA03 | Hào |
| D4 | Tệp hỏng thì sao? | Báo lỗi, không ghi, không tự sao lưu hay khởi tạo lại; người dùng sửa/di chuyển tệp rồi chạy lại | Hào + Dương (UI nói gì) |
| D5 | Hai phiên EZcli cùng chạy | Khóa tư vấn `flock` quanh `update()`; nếu bỏ thì chấp nhận last-write-wins và ghi vào README | Hào |
| D6 | Một bản ghi history hỏng | Strict theo tệp (§6.4) | Hào |
| D7 | Kiểm tra "alias trùng lệnh Linux có sẵn" đặt ở store hay service? Phụ thuộc môi trường (`PATH`, builtin) | Store nhận một predicate `is_reserved(name)` được tiêm; test dùng predicate giả | Hạnh |
| D8 | Chấp nhận các bất biến **[đề xuất]** còn lại ở §2.1 (`failed` ⇒ exit ≠ 0, `matched_text` ⊂ `command`, thứ tự thời gian) | Chấp nhận | Hào, Hạnh |
| D9 | `context.current_shell` là đường dẫn (`/bin/bash`) còn `config.default_shell` là tên (`bash`) | Giữ nguyên như ví dụ PA03; không so sánh hai trường với nhau | Hào |
| D10 | Plugin (FR11 là stretch) | Giữ fixture và validator, không triển khai store trước 24/12 | Hào |
| D11 | FIFO xóa bản ghi được alias tham chiếu: hai tệp, không có giao dịch | Ghi history trước, rồi đặt `source_history_id=null` ở alias. Nếu sập giữa chừng, lần đọc kế tiếp tự sửa tham chiếu treo thành `null` (đúng ý PA03 "alias vẫn hoạt động"). Ghi alias mới có tham chiếu treo vẫn bị từ chối | Hào, Hạnh |
| D12 | Storage không biết rule nào là "mặc định" nên không tự bắt được việc tắt rule chặn mặc định (PA03 §4.2.2) | Catalog HANH-01 xuất danh sách `rule_id` mặc định cố định; `SafetyRuleStore` nhận danh sách đó và từ chối ghi khi rule trong danh sách có `is_enabled=false` (validator tham chiếu đã mô phỏng bằng `FIXTURE_DEFAULT_BLOCKED`) | Hạnh |
| D13 | `context.current_shell` bắt buộc không rỗng (§2.1), nhưng `get_environment_context()` ghi `""` khi `$SHELL` không đặt (PowerShell, CMD): bản ghi bị từ chối `E_SCHEMA_INVALID` và không lưu được lịch sử | HAO-05 triển khai dự phòng `/bin/bash` trong `get_environment_context()` (khớp `config.default_shell=bash`, D9), với ca hồi quy trong `tests/test_history_integration.py` | Hào (HAO-03/04) |

## 10. Triển khai HA-02

Gói `src/ezcli/storage/` (tên mới; nếu `dev` đã có module trùng tên thì đổi tên gói, nội dung không đổi):

| Module | Nội dung |
|---|---|
| `errors.py` | `StorageErrorCode` (9 mã §5), `StorageError` và 3 lớp con, `SchemaViolation` (validator ném, không mang đường dẫn) |
| `validation.py` | `is_uuid4`, `is_int` (loại `bool`), `parse_timestamp` (bắt buộc múi giờ), `require_object`/`require_array`/`require_keys`, `violation` |
| `paths.py` | `config_dir()`, `data_dir()`, `storage_path(tên)`, bảng `FILE_LOCATIONS`; `EZCLI_*` > `XDG_*` (giá trị tương đối bị bỏ qua) > mặc định |
| `json_store.py` | `JsonStore.load / load_existing / write / update / backup_once` |
| `config_store.py` | `SystemConfig`, `validate_config`, `ConfigStore.load / update / save` |

- `ConfigStore.load()` tạo `config.json` mặc định ở lần chạy đầu (§4) và không bao giờ ghi khi tệp đã tồn tại.
- `update(**changes)` chỉ cho sửa 7 trường (không gồm `config_id`, `updated_at`); tên trường lạ hoặc không được sửa ném `ValueError`; giá trị sai ném `StorageValidationError` và tệp không đổi. Trường lạ trong tệp được giữ nguyên. `updated_at` tự cập nhật theo đồng hồ (tiêm được khi test).
- `JsonStore.load_existing(path, validate=)` đọc tệp và trả `None` nếu thiếu; không tạo, không ghi. `load()` dùng lại hàm này và chỉ khởi tạo từ `default_factory` khi nhận `None`. Đường đọc của `HistoryService` (§13) dùng hàm này.
- Store của History/Alias/SafetyRule (HA-03, HANH-02/03) dùng lại `JsonStore` và `validation.py`, mỗi store tự viết `validate_*` cho tệp của mình.
- **Chưa làm (có chủ đích):** khóa `flock` (D5); nối `ConfigStore` vào luồng chạy của ứng dụng (HAO-04). `llm/` hiện chưa đọc `config.json`.

## 11. Triển khai HA-03 (`HistoryStore`)

Module `ezcli/storage/history_store.py`. `format_timestamp` được chuyển sang `validation.py` để dùng chung với `config_store.py`.

| Thành phần | Vai trò |
|---|---|
| `HistoryRecord`, `RuleMatchRecord` | Bản ghi bất biến phản chiếu JSON PA03 (`to_dict`/`from_dict`); dùng thẳng `EnvironmentContext`, `SafetyLevel`, `ExecutionStatus` của `domain.models` |
| `build_history_record(...)` | Ghép prompt, lệnh, `EnvironmentContext`, `ExecutionResult`, danh sách rule khớp thành một `HistoryRecord` (HAO-04 gọi một lần cho mỗi yêu cầu) |
| `record_to_entry(record)` | Chiếu `HistoryRecord` về `HistoryEntry` 6 trường cũ để UI hiện tại chưa phải đổi |
| `validate_history(data)` | Mọi bất biến §2.1, kể cả thứ tự thời gian và trùng khóa; chỉ ném `SchemaViolation` |
| `migrate_history(data)` | Chuẩn hóa additive, idempotent (§6); trả về bản sao và cờ "đã đổi" |
| `HistoryStore.load()` | Tất cả bản ghi, cũ trước; tạo `[]` lần đầu; migrate trong bộ nhớ, **không** ghi lại |
| `HistoryStore.get(history_id)` | Một bản ghi hoặc `None` |
| `HistoryStore.append(record)` | Đọc, validate, FIFO, **một** lần ghi nguyên tử, trả lại bản ghi |
| `HistoryStore.check_integrity()` | Kiểm FK `config_id`, `rule_id` cho cả tệp (cần các provider) |

Hành vi đã chốt trong code:

- **FIFO.** Giới hạn lấy từ `max_entries()` (thường là `config.max_history_entries`), kẹp trong 1..1000. Vượt giới hạn thì bỏ phần đầu mảng trong **cùng** lần ghi.
- **D11 (đã triển khai phía history).** Sau khi ghi history thành công, store gọi `on_evicted(ids)` với các `history_id` vừa bị loại; HAO-04 nối callback này tới `AliasStore.clear_source_history`. Callback ném `StorageError` thì `append` vẫn thành công (không báo lỗi giả gây ghi trùng), các id được giữ trong `pending_evicted` và gửi lại ở lần `append` kế tiếp. Phần "alias tự sửa tham chiếu treo khi đọc" thuộc `AliasStore` (HANH-03), chưa có.
- **FK.** Chỉ kiểm khi ghi (`append`) và khi gọi `check_integrity()`; đọc thường không kiểm FK. Bỏ qua nếu không truyền provider.
- **Migration.** Lần `append` đầu tiên lên tệp cần migrate sao chép tệp gốc thành `history.json.pre-migration` (một lần, không ghi đè) rồi mới ghi. Trường lạ được giữ. Thiếu trường bắt buộc không-null là `E_SCHEMA_INVALID`, tệp không đổi.
- **Strict theo tệp (D6).** Một bản ghi hỏng làm cả tệp báo lỗi, kèm chỉ số bản ghi; ghi bị chặn như mọi tệp hỏng (§5).
- Bản ghi có `timestamp` không múi giờ bị từ chối bằng `E_SCHEMA_INVALID` (không rò `ValueError`).
- Thời gian: một lần `append` ở 1000 bản ghi mất khoảng 130 ms, `load` khoảng 90 ms (sandbox Linux). HA-04 nên giữ danh sách trong bộ nhớ thay vì gọi `load()` mỗi lần gõ phím khi tìm kiếm.

Quy tắc ánh xạ trong `build_history_record` (đối chiếu `ExecutionResult` thật, mặc định `stdout=""`, `stderr=""`):

- Lệnh không chạy (`pending`, `cancelled`, `blocked`): `stdout`, `stderr`, `exit_code`, `execution_duration_ms` đều thành `null`, dù `ExecutionResult` có `""`.
- Lệnh đã chạy: giữ `stdout`, `stderr`, thời lượng; `execution_duration_ms` bị thiếu là lỗi lập trình (`ValueError`). `success` mà `exit_code=None` thành 0.
- `failed` mà `exit_code=None` (lỗi khởi chạy, timeout) thành `FAILED_WITHOUT_EXIT_CODE = -1`, vì PA03 chỉ cho null khi chưa chạy. Giá trị này chờ D2; nếu HAO-03 tự đặt `exit_code` (đề xuất 124 cho timeout) thì hằng này chỉ còn là phương án dự phòng.
- `explanation=""` thành `null`.
- Mỗi rule khớp thành một `RuleMatchRecord` với `match_id` mới và `history_id` của bản ghi cha. `SafetyResult` hiện có chưa có `matched_rules` (mở rộng ở HANH-02), nên hàm nhận bất kỳ đối tượng có `rule_id`, `matched_text`, `evaluated_at`.
- `recorded_at` phải lấy sau khi lệnh chạy xong (hoặc bị từ chối); nếu sớm hơn `evaluated_at` thì `append` báo `E_SCHEMA_INVALID`.
- `blocked` mà không có rule khớp (ví dụ lệnh rỗng theo `safety_alias_contract.md` §3.3) bị từ chối ở schema. TUI bỏ qua đầu vào rỗng trước pipeline (TC-10) nên không được xảy ra; nếu xảy ra thì `append` ném lỗi thay vì ghi dữ liệu sai.

## 12. Nối `HistoryStore` vào application và TUI

Trước đây `application/__init__.py` và `tui/__init__.py` dùng `ezcli.history.HistoryStore` cũ, và TUI ghi cùng một kết quả hai lần: `service.record_outcome()` vào `~/.local/share/ezcli/history.json` rồi `history_store.save()` vào `.ezcli_history.json` (BUG-01). Đã nối lại như sau (patch `patches/wire_history_store.patch`):

- `CommandService(llm_client, history_recorder)`: tạo `create_history_recorder()` mặc định; có `history_view` (`HistoryEntryView`) để `/history` đọc cùng nguồn.
- `CommandService.record_outcome(prepared, result)` (chữ ký mới, thay cho `status`, `exit_code`): dựng **một** `HistoryRecord` PA03 từ `prepared.context` (snapshot lúc sinh lệnh), `prepared.generated` (prompt, command, explanation) và `ExecutionResult` (status, `result.safety`, stdout, stderr, exit code, thời lượng), rồi `append` đúng một lần. Gọi lần hai cho cùng yêu cầu không ghi gì (trả `None`). Thiếu `prepared.context` thì ném `ValueError`.
- `EZcliApp(service=...)`: bỏ tham số và thuộc tính `history_store`, bỏ khối tự dựng `HistoryEntry` và `save()`. `_execute_in_background(request_id, prepared)` chỉ gọi `service.record_outcome(prepared, result)`; lỗi lưu vẫn hiện cảnh báo, không che output, và UI luôn về `IDLE`.
- `/history` gọi `handle_history_command(service.history_view)`.
- Hủy ở `ConfirmScreen` (`N`/`Esc`) vẫn **không** ghi lịch sử (PA04 TC-02).

Hệ quả cần biết:

- Lần ghi đầu tiên tạo `config.json` mặc định ở `~/.config/ezcli/` nếu chưa có (cần `config_id` cho bản ghi).
- Thông báo lỗi lưu hiện nguyên `str(exc)` (ví dụ `E_JSON_MALFORMED: ...`); chuyển sang tiếng Việt là việc của lớp xử lý lỗi (D4).
- Test hiện có cần đổi nếu dùng `EZcliApp(history_store=...)`, `CommandService(history_store=...)`, fake `record_outcome(prepared, status=..., exit_code=...)` hoặc `handle_history_command(HistoryStore(...))`. Tìm bằng `grep -rn "history_store\|record_outcome\|HistoryStore" tests`.
- `.ezcli_history.json` không còn được ghi; nên xóa khỏi repo và thêm vào `.gitignore` (không nhập dữ liệu cũ, xem §6).

**Phụ thuộc chưa có:**

- **Lệnh bị chặn.** Hiện luồng TUI không gọi `record_outcome` khi bị chặn hoặc hủy (giữ nguyên hành vi cũ). Khi cần ghi lệnh `blocked`, PA03 yêu cầu đúng một rule khớp, mà bộ kiểm tra hiện tại chưa trả `matched_rules` (HANH-02); lúc đó `record()` sẽ ném `E_SCHEMA_INVALID`.
- **`exit_code` khi failed không có mã thoát** (D2): mapping dùng `-1`.
- **`context.captured_at` phải có múi giờ**, nếu không `append` ném `E_SCHEMA_INVALID`.

## 13. Triển khai HA-04 (`HistoryService`)

Module `ezcli/storage/history_service.py` (dịch vụ) và `ezcli/storage/fuzzy.py` (so khớp mờ, hàm thuần). Chữ ký theo `ui_contract.md` §3.2:

| Phương thức | Hành vi |
|---|---|
| `list_entries()` | Mọi bản ghi, **mới nhất trước**; `[]` nếu tệp chưa có hoặc rỗng |
| `search_entries(query, *, ranked=True)` | Tìm mờ theo `prompt` và `command`; `query` rỗng hoặc toàn khoảng trắng trả như `list_entries()`; không khớp trả `[]` |
| `get_entry(history_id)` | Một bản ghi hoặc `None` |
| `create_history_service(store=None, history_path=None)` | Dịch vụ trên cùng `history.json` mà `HistoryRecorder` ghi |

**Kiểu trả về là `HistoryRecord`, không phải `HistoryEntry` của domain.** `ui_contract.md` viết `HistoryEntry`, nhưng lớp domain chỉ có 6 trường (không có `history_id`, `stdout`, `stderr`, `working_directory`) mà `get_entry` và khung chi tiết cần. `HistoryRecord` là thực thể PA03 đầy đủ. Cần Dương xác nhận (và sửa chữ trong `ui_contract.md`). Nếu có chỗ chỉ cần 6 trường thì dùng `record_to_entry`.

- **Chỉ đọc, không tạo tệp.** Dịch vụ đọc qua `HistoryStore.load_snapshot()` (dùng `JsonStore.load_existing()`): tệp chưa có thì trả `[]` và **không tạo** `history.json`, để lần đọc đầu không ghi đè bản ghi đầu tiên do tiến trình khác vừa ghi. Tệp hỏng hoặc định dạng cũ thì ném `StorageError` (`E_JSON_MALFORMED`, `E_SCHEMA_INVALID`...) và để nguyên tệp; UI hiện thông báo và cho `Esc` (ui_contract §2.2). `HistoryStore.load()` vẫn tạo `[]` khi tệp chưa tồn tại (§4) và chỉ dành cho đường ghi.
- **Bộ nhớ đệm.** Dịch vụ giữ danh sách đã đọc khi tệp không đổi (kiểm bằng thời gian sửa, thời gian đổi metadata, quyền truy cập, kích thước, inode). Tệp đổi (`append` mới, FIFO hoặc `chmod`) thì tự nạp lại, nên thu hồi quyền đọc được báo là `E_PERMISSION_DENIED` thay vì trả dữ liệu cũ. Lần đọc lỗi không được lưu đệm.
- **Tìm mờ.** Không phân biệt dấu và hoa thường (kể cả `đ`); mọi từ của truy vấn phải khớp; từ từ 4 ký tự trở lên chịu một lỗi gõ (đảo hai chữ cái tính là một). Điểm của một từ lấy **lần xuất hiện mạnh nhất** (`docker` trong `nodocker docker` tính là đầu từ). Điểm bằng nhau thì mới nhất trước.
