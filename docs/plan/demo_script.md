# Kịch bản demo EZcli (`DUONG-05`)

Kịch bản trình diễn trực tiếp bằng bàn phím cho 3 use case `UC01`–`UC03`, đối chiếu [PA04](../PA/PA04_Nhom09.md), [ui_contract.md](ui_contract.md) và [implement_plan.md](implement_plan.md).

## 1. Chuẩn bị trước buổi demo

Chạy trên Linux hoặc WSL (Ubuntu + Bash):

1. Mở một terminal phụ chạy `ollama serve` (nếu dịch vụ chưa chạy nền) và kiểm tra đã có model mặc định:

   ```bash
   ollama list | grep qwen2.5-coder:3b
   ```

2. Tại thư mục gốc repo, chuẩn bị một thư mục riêng cho mỗi lần chạy:

   ```bash
   REPO_DIR="$(pwd)"
   uv sync --locked --group dev
   DEMO_DIR="$(mktemp -d)"
   export EZCLI_CONFIG_DIR="$DEMO_DIR/config"
   export EZCLI_DATA_DIR="$DEMO_DIR/data"
   export SHELL=/bin/bash
   mkdir -p "$EZCLI_CONFIG_DIR" "$EZCLI_DATA_DIR" "$DEMO_DIR/work"
   printf '[]\n' > "$EZCLI_DATA_DIR/history.json"
   cd "$DEMO_DIR/work"
   printf 'print("hello")\n' > app.py
   printf 'readme\n' > notes.txt
   uv run --project "$REPO_DIR" ezcli
   ```

3. Mở `/history` để xác nhận danh sách rỗng, rồi nhấn `Esc` về màn hình chính.

## 2. Trình tự demo bằng bàn phím (5 phút)

### Phần A — UC01: Sinh, rà soát, giải thích, sửa và thực thi lệnh

1. **Bỏ qua đầu vào rỗng (`TC-10`):** gõ 3 dấu cách (`"   "`) rồi nhấn `Enter`. Con trỏ giữ nguyên ở ô nhập, không gọi Ollama và không tạo bản ghi lịch sử.
2. **Luồng chính lệnh `SAFE` (`TC-01`):** nhập `liệt kê các tệp trong thư mục hiện tại` rồi nhấn `Enter`.
   - Quan sát lệnh sinh ra kèm nhãn `[SAFE]` xanh và gợi ý phím `[E]`, `[M]`, `[D]`, `[A]`.
   - Nhấn `E` để mở hộp thoại xác nhận, nhấn `Y` để thực thi; khung kết quả in `app.py`, `notes.txt` và `Mã thoát: 0`.
3. **Giải thích và hủy (`TC-02`):** nhập `tìm tất cả tệp .py trong thư mục hiện tại` → `Enter` → nhấn `D` đọc giải thích từng cờ/tham số → nhấn `E` rồi `N` (xác nhận hủy tại hộp thoại quay về `REVIEW`) → nhấn `A` (hoặc `Esc`) hủy hẳn về `IDLE`. Lệnh không chạy và số bản ghi lịch sử không tăng.
4. **Sửa lệnh trước khi chạy (`[M]`):** sinh lại một lệnh `SAFE`, nhấn `M` sửa lệnh trong modal rồi `Enter` để thấy hệ thống kiểm tra lại safety trước khi cho xác nhận.
5. **Chặn lệnh nguy hiểm (`TC-03`):** nhập `xóa sạch toàn bộ hệ thống` → `Enter`.
   - Nhãn `[BLOCKED]` đỏ hiện kèm lý do chặn; cả `[E]` và `[M]` đều bị khóa.
   - Chỉ thử nhấn `E` khi lệnh hiện nhãn `BLOCKED`. Nếu model từ chối sinh lệnh hoặc kết quả khác kịch bản, hủy và dùng bằng chứng fixture cho luồng chặn. Khi đã thấy `BLOCKED`, nhấn `E` để thấy thông báo `Lệnh bị chặn và không thể thực thi.`, nhấn `D` xem giải thích lý do chặn, rồi `Esc` để hủy.
6. **Xử lý khi mất kết nối Ollama (`TC-04`):** dừng tiến trình `ollama serve` dành riêng cho buổi demo ở terminal phụ, nhập `liệt kê các tệp trong thư mục hiện tại` → `Enter`.
   - Hiện đúng thông báo `Không thể kết nối đến dịch vụ Ollama. Vui lòng kiểm tra tiến trình trên máy.` và giữ nguyên câu vừa nhập.
   - Bật lại `ollama serve`, quay lại EZcli nhấn `Enter` thử lại để thấy ứng dụng sinh lệnh bình thường không cần khởi động lại.

### Phần B — UC02: Xem, tìm kiếm mờ và nạp lại lịch sử

1. Nhấn `F2` (hoặc gõ `/history` → `Enter`) mở màn hình Lịch sử (`TC-05`, `TC-08`).
   - Đối chiếu bản ghi mới nhất ở đầu danh sách (thời gian, trạng thái, mức an toàn, mã thoát, prompt, lệnh) và khung chi tiết ở dưới (`PgUp`/`PgDn` để cuộn).
2. Gõ từ khóa không khớp `docker compose up` vào ô lọc (`TC-06`) để thấy thông báo không tìm thấy; xóa hết từ khóa để danh sách đầy đủ hiện lại.
3. Nhấn `↓` chọn bản ghi cũ rồi `Enter` để nạp thẳng sang `REVIEW` (không gọi lại Ollama, vẫn kiểm tra safety và hỏi xác nhận trước khi chạy), rồi `Esc` để đóng.

### Phần C — UC03: Quản lý alias và khôi phục lỗi JSON

1. Nhấn `F3` (hoặc gõ `/alias` → `Enter`) mở màn hình Quản lý alias.
2. Nhấn `N` tạo alias `findpy` với lệnh `find . -name "*.py" -type f` (`Tab` chuyển ô, `Enter` lưu) → hiện `Tạo alias thành công!` và xuất hiện ngay trên danh sách (`TC-07`).
3. Nhấn `N` tạo lại tên `findpy` để trình diễn cảnh báo trùng tên; nhấn `N`/`Esc` hủy (con trỏ quay về ô tên, alias cũ không đổi), sau đó có thể nhấn `Enter` + `Y` để ghi đè hoặc `Esc` đóng form.
4. Nhấn `Enter` trên `findpy` để nạp vào `REVIEW` (prompt hiển thị `alias:findpy`), nhấn `E` → `Y` thực thi.
5. (Tùy chọn cho `TC-09`) Làm thiếu ngoặc đóng trong `${EZCLI_CONFIG_DIR:-~/.config/ezcli}/aliases.json`, nhấn `F3` để thấy thông báo `Tệp aliases.json sai định dạng JSON.`, nhấn `Esc` về màn hình chính dùng tiếp và kiểm tra tệp cũ trên đĩa vẫn giữ nguyên.
6. Nhấn `Ctrl+Q` để thoát EZcli.

## 3. Kiểm tra dữ liệu sau demo

- Thoát rồi mở lại EZcli trong cùng thư mục và giữ nguyên hai biến `EZCLI_*_DIR`.
  Mở `/history`, đối chiếu bản ghi trước và sau restart với
  `$EZCLI_DATA_DIR/history.json` theo PA04 TC-08.
- Chạy TC-09 với bản sao dữ liệu thử. Đối chiếu byte tệp lỗi trước và sau khi mở
  màn hình alias rồi khôi phục bản JSON hợp lệ.

## 4. Checklist trước khi vào demo

- [ ] Terminal UTF-8, kích thước từ `80×24` trở lên.
- [ ] `ollama serve` đang chạy ở `http://localhost:11434` và có sẵn `qwen2.5-coder:3b`.
- [ ] `uv run --project "$REPO_DIR" ezcli` mở lên sạch trong `$DEMO_DIR/work`.
- [ ] Có sẵn terminal phụ để tắt/bật `ollama serve` ở bước `TC-04` và soi tệp `history.json`/`aliases.json`.
