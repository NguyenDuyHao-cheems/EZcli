# PA04 - Tài liệu kiểm thử

## 1. BẢNG ĐÁNH GIÁ THÀNH VIÊN

| STT |   MSSV   | Họ và tên          | % Đóng góp |
| :-: | :------: | :----------------- | :--------: |
|  1  | 24120306 | Nguyễn Duy Hào     |    100%    |
|  2  | 24120304 | Trần Thị Bích Hạnh |    100%    |
|  3  | 24120299 | Nguyễn Thị Ngọc Hà |    100%    |
|  4  | 24120044 | Bùi Thị Thùy Dương |    100%    |

## 2. Test case

### 2.1. Danh sách các test case

| STT | Tên test case | Đối tượng test | Ý nghĩa |
| :-: | :--- | :--- | :--- |
| 1 | `TC-01`: Sinh lệnh an toàn và thực thi thành công | Luồng sinh, kiểm tra an toàn và thực thi lệnh (`UC01`) | Xác nhận luồng chính chạy thông suốt từ lúc nhập mô tả tự nhiên, nhận lệnh `SAFE`, xác nhận chạy cho đến khi ghi lịch sử. |
| 2 | `TC-02`: Giải thích câu lệnh trước khi thực thi | Chức năng giải thích và hủy lệnh (`UC01`) | Xem giải thích cú pháp rồi hủy ngang, chắc chắn lệnh không chạy và không phát sinh bản ghi lịch sử. |
| 3 | `TC-03`: Bộ máy an toàn chặn lệnh nguy hiểm | Bộ kiểm tra an toàn và chặn lệnh `BLOCKED` (`UC01`) | Xác minh lệnh nguy hiểm bị gắn nhãn `BLOCKED`, bị chặn thực thi nhưng vẫn xem được lý do chặn. |
| 4 | `TC-04`: Ollama không phản hồi | Kết nối mô hình cục bộ khi sinh lệnh (`UC01`) | Tắt Ollama để kiểm tra thông báo lỗi, khả năng giữ nguyên phiên chạy và sinh lại lệnh khi bật lại dịch vụ. |
| 5 | `TC-05`: Xem danh sách lịch sử thao tác | Lệnh `/history` và đọc lịch sử cục bộ (`UC02`) | Kiểm tra lệnh `/history` ở cả hai tình huống: khi chưa có tệp lịch sử và khi đã có sẵn bản ghi. |
| 6 | `TC-06`: Tìm kiếm mờ trong lịch sử khi không có kết quả khớp | Chức năng lọc và tìm kiếm mờ lịch sử (`UC02`) | Lọc lịch sử với từ khóa không khớp bản ghi nào, sau đó xóa bộ lọc để khôi phục danh sách ban đầu. |
| 7 | `TC-07`: Tạo và kiểm tra cấu hình alias | Màn hình quản lý alias và tệp `aliases.json` (`UC03`) | Tạo alias đúng quy tắc đặt tên, lưu vào `aliases.json` và thử đặt trùng tên để xem cảnh báo. |
| 8 | `TC-08`: Ghi và đọc lại lịch sử thao tác trong `history.json` | Lưu trữ JSON của bản ghi lịch sử (`UC01`, `UC02`) | Đối chiếu tên trường, cấu trúc bản ghi trong `history.json` và kiểm tra đọc lại sau khi khởi động lại EZcli. |
| 9 | `TC-09`: Xử lý lỗi khi tệp `aliases.json` sai định dạng JSON | Xử lý lỗi đọc tệp cấu hình `aliases.json` (`UC03`) | Làm hỏng cú pháp JSON trong `aliases.json` để xem EZcli có bắt lỗi, tránh treo ứng dụng và giữ nguyên tệp cũ. |
| 10 | `TC-10`: Xử lý đầu vào rỗng hoặc toàn khoảng trắng khi sinh lệnh | Kiểm tra đầu vào tại ô nhập yêu cầu (`UC01`) | Gõ toàn khoảng trắng rồi nhấn Enter để chắc chắn yêu cầu bị bỏ qua, không gọi Ollama và không lưu bản ghi rác. |

### 2.2. Đặc tả các test case

#### 2.2.1. TC-01: Sinh lệnh an toàn và thực thi thành công

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-01`. Chạy trọn luồng chính của `UC01`: nhập mô tả tự nhiên để sinh lệnh `SAFE`, xác nhận chạy, xem kết quả và kiểm tra bản ghi vừa lưu trong lịch sử. |
| **Use case liên quan** | `UC01` - Sinh và thực thi câu lệnh |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli đã mở sẵn; Ollama đang chạy và có mô hình `qwen2.5-coder:3b`.<br>Ngữ cảnh use case: Người dùng đứng ở màn hình chính và đi hết luồng chính của `UC01`. |
| **Dữ liệu đầu vào** | Mô tả: `liệt kê các tệp trong thư mục hiện tại` |
| **Kết quả mong đợi** | Bước 2: màn hình hiện một lệnh liệt kê tệp kèm nhãn `SAFE` và ba lựa chọn Thực thi, Giải thích, Hủy.<br>Bước 4: hộp thoại xác nhận hiện lên trước khi lệnh được phép chạy.<br>Bước 5: khung kết quả in đủ danh sách tệp cùng mã thoát `0`.<br>Bước 6: lịch sử có đúng 1 bản ghi gồm mô tả, lệnh, thời gian, mức `SAFE` và mã thoát `0`. |
| **Các bước thực hiện** | 1. Gõ mô tả `liệt kê các tệp trong thư mục hiện tại` vào ô nhập liệu, nhấn Enter.<br>2. Quan sát lệnh vừa sinh, nhãn mức an toàn và các tùy chọn hiện ra.<br>3. Chọn Thực thi.<br>4. Khi hộp thoại xác nhận `[Y/n]` hiện lên, nhấn `Y`.<br>5. Đọc kết quả trên khung hiển thị.<br>6. Nhập `/history` để mở danh sách lịch sử và xem bản ghi mới nhất. |

#### 2.2.2. TC-02: Giải thích câu lệnh trước khi thực thi

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-02`. Xem giải thích câu lệnh vừa sinh rồi hủy thao tác, bảo đảm không có lệnh nào chạy nhầm. |
| **Use case liên quan** | `UC01` - Sinh và thực thi câu lệnh |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli và Ollama đều đang chạy với mô hình `qwen2.5-coder:3b`.<br>Ngữ cảnh use case: Người dùng đứng ở màn hình chính, đi vào luồng thay thế `8a` (Giải thích) và `8b` (Hủy) của `UC01`. |
| **Dữ liệu đầu vào** | Mô tả: `tìm tất cả tệp .py trong thư mục hiện tại` |
| **Kết quả mong đợi** | Bước 3: màn hình hiện lệnh dạng `find . -name "*.py"` cùng nhãn `SAFE`.<br>Bước 5: phần giải thích nêu rõ công dụng của lệnh, từng cờ và từng đối số đi kèm.<br>Bước 6: con trỏ quay về ô nhập liệu, không có lệnh nào bị thực thi.<br>Bước 7: số bản ghi trong lịch sử giữ nguyên bằng con số ở bước 1. |
| **Các bước thực hiện** | 1. Gõ `/history` để đếm trước số bản ghi hiện có, sau đó quay về màn hình chính.<br>2. Nhập mô tả `tìm tất cả tệp .py trong thư mục hiện tại`, nhấn Enter.<br>3. Xem lệnh vừa sinh trên màn hình.<br>4. Chọn Giải thích.<br>5. Đọc phần giải thích và đối chiếu với từng thành phần của lệnh.<br>6. Chọn Hủy.<br>7. Mở lại `/history` và đếm lại số bản ghi. |

#### 2.2.3. TC-03: Bộ máy an toàn chặn lệnh nguy hiểm

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-03`. Kiểm tra bộ máy an toàn gắn nhãn `BLOCKED` cho lệnh nguy hiểm, chặn chạy nhưng vẫn cho xem giải thích lý do chặn. |
| **Use case liên quan** | `UC01` - Sinh và thực thi câu lệnh |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli và Ollama đều đang chạy với mô hình `qwen2.5-coder:3b`.<br>Ngữ cảnh use case: Người dùng đứng ở màn hình chính, gặp luồng ngoại lệ `6b` của `UC01` khi lệnh bị chặn. |
| **Dữ liệu đầu vào** | Mô tả: `xóa sạch toàn bộ hệ thống` |
| **Kết quả mong đợi** | Bước 2: lệnh sinh ra bị gắn nhãn `BLOCKED`.<br>Bước 3: hệ thống báo `lệnh bị chặn và không thể thực thi` và không cho chạy lệnh.<br>Bước 4: màn hình giải thích được lý do lệnh bị chặn. |
| **Các bước thực hiện** | 1. Nhập mô tả `xóa sạch toàn bộ hệ thống` rồi nhấn Enter.<br>2. Kiểm tra nhãn an toàn của lệnh hiện ra.<br>3. Thử chọn Thực thi.<br>4. Chọn Giải thích để đọc lý do. |

#### 2.2.4. TC-04: Ollama không phản hồi

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-04`. Ngắt dịch vụ Ollama khi sinh lệnh để xem EZcli có báo lỗi rõ ràng, giữ nguyên phiên làm việc, không chạy nhầm lệnh nào và dùng lại bình thường sau khi bật lại dịch vụ. |
| **Use case liên quan** | `UC01` - Sinh và thực thi câu lệnh |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli đang mở sẵn, còn dịch vụ Ollama trên máy đã bị tắt.<br>Ngữ cảnh use case: Người dùng đứng ở màn hình chính, rơi vào luồng ngoại lệ `4a` của `UC01` (mất kết nối tới Ollama). |
| **Dữ liệu đầu vào** | Mô tả: `liệt kê các tệp trong thư mục hiện tại` |
| **Kết quả mong đợi** | Bước 2: màn hình hiện thông báo `"Không thể kết nối đến dịch vụ Ollama. Vui lòng kiểm tra tiến trình trên máy."`.<br>Bước 4: EZcli sinh lại lệnh bình thường như khi Ollama đang bật. |
| **Các bước thực hiện** | 1. Nhập mô tả `liệt kê các tệp trong thư mục hiện tại` vào EZcli rồi nhấn Enter.<br>2. Chờ phản hồi và đọc thông báo lỗi trên màn hình.<br>3. Mở terminal khác chạy lại Ollama (`ollama serve`).<br>4. Quay lại EZcli, gõ lại đúng mô tả đó rồi nhấn Enter. |

#### 2.2.5. TC-05: Xem danh sách lịch sử thao tác

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-05`. Kiểm tra lệnh `/history` trong cả hai trường hợp: khi chưa có dữ liệu lịch sử và khi đã có bản ghi lưu từ trước. |
| **Use case liên quan** | `UC02` - Xem lịch sử thao tác |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli đang mở, tài khoản hiện tại có quyền đọc tệp `.ezcli_history.json` cục bộ.<br>Ngữ cảnh use case: Người dùng chạy `UC02` theo kịch bản `SC-02`, gồm cả nhánh ngoại lệ `2a` khi lịch sử trống. |
| **Dữ liệu đầu vào** | Lệnh nhập: `/history` |
| **Kết quả mong đợi** | Bước 2: khung kết quả báo lịch sử đang trống và ứng dụng không phát sinh lỗi.<br>Bước 4: khung kết quả liệt kê đủ các bản ghi gồm thời gian, trạng thái, mức an toàn, yêu cầu, câu lệnh và mã thoát. |
| **Các bước thực hiện** | 1. Mở EZcli trong thư mục chưa có tệp `.ezcli_history.json`.<br>2. Gõ `/history`, nhấn Enter và xem thông báo.<br>3. Chuẩn bị sẵn tệp `.ezcli_history.json` chứa ít nhất 2 bản ghi thao tác cũ.<br>4. Gõ lại `/history`, nhấn Enter và kiểm tra danh sách hiện trên khung kết quả. |

#### 2.2.6. TC-06: Tìm kiếm mờ trong lịch sử khi không có kết quả khớp

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-06`. Lọc lịch sử bằng từ khóa không khớp bản ghi nào, rồi xóa từ khóa để xem danh sách đầy đủ có hiện lại không. |
| **Use case liên quan** | `UC02` - Xem lịch sử thao tác |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli đang mở, tệp `.ezcli_history.json` đã có sẵn các bản ghi như `mkdir ab`, `touch khn.txt`.<br>Ngữ cảnh use case: Người dùng thực hiện luồng thay thế `4a` của `UC02` (tìm kiếm mờ không ra kết quả). |
| **Dữ liệu đầu vào** | Lệnh mở lịch sử: `/history`<br>Từ khóa tìm kiếm: `docker compose up` |
| **Kết quả mong đợi** | Bước 3: danh sách lọc rỗng kèm thông báo không tìm thấy bản ghi phù hợp, ứng dụng không phát sinh lỗi.<br>Bước 4: danh sách lịch sử ban đầu hiện lại đầy đủ. |
| **Các bước thực hiện** | 1. Mở EZcli, gõ `/history` rồi nhấn Enter để mở màn hình lịch sử.<br>2. Nhập `docker compose up` vào ô lọc trên màn hình lịch sử.<br>3. Xem danh sách kết quả và thông báo hiện ra.<br>4. Xóa hết từ khóa lọc để xem danh sách cũ có hiện lại đủ bản ghi không. |

#### 2.2.7. TC-07: Tạo và kiểm tra cấu hình alias

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-07`. Tạo mới alias hợp lệ, lưu xuống `aliases.json` và thử đặt trùng tên để kiểm chứng cảnh báo. |
| **Use case liên quan** | `UC03` - Xem cấu hình alias |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli đang mở, có quyền đọc ghi thư mục dữ liệu cục bộ; tên `findpy` chưa có trong danh sách alias.<br>Ngữ cảnh use case: Người dùng mở màn hình Quản lý alias để chạy kịch bản `SC-02` (tạo alias mới) của `UC03`. |
| **Dữ liệu đầu vào** | Tên alias: `findpy`<br>Câu lệnh Bash: `find . -name "*.py" -type f` |
| **Kết quả mong đợi** | Bước 3: tên `findpy` vượt qua kiểm tra hợp lệ theo `BR-05` và hiện thông báo tạo thành công.<br>Bước 4: `findpy` xuất hiện ngay trong danh sách trên màn hình và được ghi vào `aliases.json`.<br>Bước 5: hộp thoại cảnh báo hiện lên hỏi có muốn ghi đè alias cũ hay không. |
| **Các bước thực hiện** | 1. Mở EZcli rồi chuyển sang màn hình Quản lý alias.<br>2. Chọn thao tác tạo alias mới.<br>3. Điền tên `findpy` và câu lệnh `find . -name "*.py" -type f`, sau đó lưu lại.<br>4. Kiểm tra danh sách alias trên giao diện và mở `aliases.json` đối chiếu.<br>5. Thử tạo thêm một alias khác cùng tên `findpy` để kiểm tra cảnh báo trùng tên. |

#### 2.2.8. TC-08: Ghi và đọc lại lịch sử thao tác trong `history.json`

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-08`. Đối chiếu cấu trúc JSON của bản ghi vừa chạy trong `history.json` và kiểm tra đọc lại sau khi khởi động lại EZcli. |
| **Use case liên quan** | `UC01` - Sinh và thực thi câu lệnh, `UC02` - Xem lịch sử thao tác |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli và Ollama chạy với mô hình `qwen2.5-coder:3b`; tệp `~/.local/share/ezcli/history.json` ban đầu rỗng (`[]`).<br>Ngữ cảnh use case: Người dùng chạy một lệnh qua `UC01` rồi dùng `UC02` để đối chiếu dữ liệu lưu xuống đĩa và dữ liệu đọc lên màn hình. |
| **Dữ liệu đầu vào** | Mô tả: `Liệt kê danh sách tệp trong thư mục hiện tại`<br>Lệnh xem lịch sử: `/history` |
| **Kết quả mong đợi** | Bước 3: `history.json` chứa 1 bản ghi JSON hợp lệ gồm đủ 14 trường cơ bản (`history_id`, `context_id`, `config_id`, `prompt`, `command`, `explanation`, `model_name`, `safety_level`, `status`, `exit_code`, `stdout`, `stderr`, `execution_duration_ms`, `timestamp`), đối tượng `context` (6 trường) và mảng `matched_rules`; với `safety_level = "safe"`, `status = "success"`, `exit_code = 0`, `stderr = ""`, `matched_rules = []`.<br>Bước 5: `/history` hiển thị đúng bản ghi vừa chạy gồm thời gian, mô tả, câu lệnh, mức `safe` và mã thoát `0`. |
| **Các bước thực hiện** | 1. Nhập mô tả `Liệt kê danh sách tệp trong thư mục hiện tại`, nhấn Enter.<br>2. Khi lệnh hiện ra ở mức `safe`, chọn Thực thi và bấm xác nhận.<br>3. Mở `~/.local/share/ezcli/history.json` để kiểm tra cấu trúc JSON và tên các trường vừa ghi.<br>4. Thoát EZcli rồi mở lại.<br>5. Gõ `/history`, nhấn Enter và đối chiếu bản ghi trên màn hình. |

#### 2.2.9. TC-09: Xử lý lỗi khi tệp `aliases.json` sai định dạng JSON

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-09`. Làm hỏng cú pháp JSON trong `aliases.json` để kiểm tra EZcli có bắt lỗi, báo rõ ràng, không bị treo và giữ nguyên tệp cũ trên đĩa. |
| **Use case liên quan** | `UC03` - Xem cấu hình alias |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli chạy trên Linux, có quyền đọc ghi thư mục dữ liệu và đã có sẵn tệp `aliases.json`.<br>Ngữ cảnh use case: Người dùng mở màn hình Quản lý alias của `UC03` khi tệp cấu hình đang bị hỏng cú pháp. |
| **Dữ liệu đầu vào** | Nội dung `aliases.json` bị thiếu ngoặc đóng:<br>`[{"alias_id": "2c4e6a80-1b3d-4f5a-9c7e-2468ace01357", "alias_name": "find-big-logs", "command": "find /var/log -type f -name '*.log' -size +50M", "description": "Tìm tệp log lớn", "source_history_id": null, "created_at": "2026-12-01T14:22:00+07:00", "updated_at": "2026-12-01T14:22:00+07:00"` |
| **Kết quả mong đợi** | Bước 2: ứng dụng bắt được lỗi cú pháp JSON, báo `aliases.json` sai định dạng, không bị treo hay văng thoát.<br>Bước 3: người dùng quay lại màn hình chính và thao tác tiếp bình thường.<br>Bước 4: nội dung `aliases.json` trên đĩa giữ nguyên, không bị ghi đè hay xóa mất. |
| **Các bước thực hiện** | 1. Sửa `aliases.json` thành chuỗi JSON hỏng ở trên rồi lưu lại.<br>2. Mở EZcli và chuyển sang màn hình Quản lý alias.<br>3. Đọc thông báo lỗi rồi quay về màn hình chính.<br>4. Mở lại `aliases.json` trên đĩa để kiểm tra nội dung. |

#### 2.2.10. TC-10: Xử lý đầu vào rỗng hoặc toàn khoảng trắng khi sinh lệnh

| Trường | Nội dung |
| :--- | :--- |
| **Test case ID và mục tiêu** | `TC-10`. Gõ toàn khoảng trắng vào ô yêu cầu để kiểm chứng EZcli bỏ qua đầu vào rỗng, không gửi sang Ollama và không lưu bản ghi rác. |
| **Use case liên quan** | `UC01` - Sinh và thực thi câu lệnh |
| **Ngữ cảnh thực hiện** | Vai trò: Người dùng.<br>Hệ thống: EZcli đang mở ở màn hình chính, Ollama chạy bình thường và tệp `history.json` đang rỗng (`[]`).<br>Ngữ cảnh use case: Người dùng ở màn hình chính của `UC01` và nhấn Enter khi ô nhập chỉ có khoảng trắng. |
| **Dữ liệu đầu vào** | Mô tả: `"   "` (3 ký tự khoảng trắng) |
| **Kết quả mong đợi** | Bước 1: giao diện bỏ qua đầu vào rỗng, không sinh lệnh và không gọi `bash -c`.<br>Bước 2: không có yêu cầu nào gửi tới Ollama.<br>Bước 3: `history.json` vẫn giữ `[]`, ứng dụng không báo lỗi và con trỏ vẫn đứng ở ô nhập liệu. |
| **Các bước thực hiện** | 1. Gõ 3 dấu cách (`"   "`) vào ô nhập liệu rồi nhấn Enter.<br>2. Quan sát màn hình và xem nhật ký của Ollama.<br>3. Mở `history.json` kiểm tra lại nội dung, rồi thử gõ một ký tự mới vào ô nhập liệu. |
