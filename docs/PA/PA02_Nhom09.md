# 1. BẢNG ĐÁNH GIÁ THÀNH VIÊN

| STT |   MSSV   | Họ và tên          | % Đóng góp | Chữ ký |
| :-: | :------: | :----------------- | :--------: | :----: |
|  1  | 24120306 | Nguyễn Duy Hào     |    100%    |        |
|  2  | 24120304 | Trần Thị Bích Hạnh |    100%    |        |
|  3  | 24120299 | Nguyễn Thị Ngọc Hà |    100%    |        |
|  4  | 24120044 | Bùi Thị Thùy Dương |    100%    |        |

## 2. MÔ TẢ BÀI TOÁN

### 2.1. Bối cảnh và vấn đề cần giải quyết

#### Đối tượng sử dụng

Lập trình viên, sinh viên ngành Công nghệ thông tin và quản trị viên hệ thống làm việc thường xuyên trong môi trường dòng lệnh (CLI).

#### Vấn đề thực tế

* Thao tác trên dòng lệnh:
  * Người dùng phải nhớ nhiều cú pháp, cờ lệnh (flag) và tham số của từng tiện ích.
  * Khi gặp lệnh phức tạp hoặc ít dùng, người dùng thường phải rời terminal để tra cứu tài liệu hoặc mở công cụ AI trên trình duyệt, làm gián đoạn luồng làm việc và dễ dán sai lệnh vào shell.
* Rủi ro khi dùng LLM sinh lệnh:
  * Lệnh sinh ra có thể không khớp với môi trường thực tế như khác thư mục làm việc, khác shell hoặc không tương thích hệ điều hành.
  * Nguy cơ ảnh hưởng hệ thống: xóa nhầm tệp, đổi quyền truy cập, ghi đè dữ liệu hoặc tắt máy ngoài ý muốn nếu thực thi mà không kiểm tra trước.
* Hạn chế của Cloud AI:
  * Gửi ngữ cảnh terminal và đường dẫn tệp lên các API đám mây tiềm ẩn rủi ro lộ dữ liệu nội bộ.
  * Phụ thuộc hoàn toàn vào kết nối Internet.

### 2.2. Giải pháp và quy trình nghiệp vụ

EZcli là ứng dụng TUI (Terminal User Interface) chạy cục bộ (local-first). Phần mềm nhận mô tả bằng ngôn ngữ tự nhiên, chuyển thành lệnh Bash qua mô hình ngôn ngữ chạy nội bộ và kiểm tra an toàn trước khi thực thi.

Quy trình xử lý chính gồm 6 bước:

1. Tiếp nhận yêu cầu: Người dùng nhập mô tả tác vụ bằng ngôn ngữ tự nhiên trong giao diện TUI.
2. Thu thập ngữ cảnh tự động: Hệ thống đọc thông tin môi trường hiện tại (đường dẫn thư mục làm việc, shell đang chạy, hệ điều hành) để bổ sung vào prompt cho LLM.
3. Sinh lệnh: Hệ thống gửi yêu cầu kèm ngữ cảnh đến LLM qua Ollama cục bộ, chuẩn hóa đầu ra thành một lệnh Bash duy nhất.
4. Kiểm tra an toàn: Lệnh sinh ra được đối chiếu với bộ quy tắc regex để phân loại theo ba mức:
   * `safe`: Lệnh an toàn (đọc dữ liệu, truy vấn thông thường).
   * `warning`: Lệnh có thể thay đổi tệp hoặc trạng thái hệ thống, yêu cầu hiển thị cảnh báo.
   * `blocked`: Lệnh phá hoại nguy hiểm (xóa đệ quy cưỡng chế, định dạng ổ đĩa, tắt máy); hệ thống từ chối thực thi.
5. Xem lại và thực thi: Người dùng xem lệnh, mức an toàn và có thể chọn xem giải thích chi tiết. Hệ thống chỉ chạy lệnh qua Bash khi người dùng bấm xác nhận rõ ràng.
6. Ghi lịch sử: Hệ thống lưu câu mô tả ban đầu, lệnh sinh ra, thời gian, mức an toàn, kết quả trả về và mã thoát (exit code) vào tệp lưu trữ cục bộ.

### 2.3. Môi trường hoạt động

* Hệ điều hành: Linux (Ubuntu, Debian, Fedora...).
* Môi trường thực thi lệnh: GNU Bash (`bash -c`).
* Runtime ứng dụng: Python 3.12 trở lên.
* Giao diện: TUI chạy trong terminal, điều khiển bằng bàn phím (xây dựng bằng thư viện `textual`).
* Runtime mô hình AI: Ollama chạy cục bộ tại `localhost:11434`, mô hình mặc định: `qwen2.5-coder:3b`.
* Môi trường mạng: Ngoại tuyến (offline).
* Lưu trữ dữ liệu: Tệp JSON cục bộ trên máy tại `~/.local/share/ezcli/history.json`.

### 2.4. Ràng buộc và phạm vi triển khai

#### Ràng buộc kỹ thuật

* Ngôn ngữ và công cụ: Toàn bộ hệ thống viết bằng Python 3.12 trở lên, quản lý gói bằng `uv`.
* Giao tiếp LLM: Sử dụng interface trừu tượng tách biệt logic xử lý khỏi Ollama để có thể mock khi chạy kiểm thử.
* Quy tắc an toàn:
  * Chạy lệnh qua tiến trình con (`subprocess`) có thiết lập thời gian chờ tối đa.
  * Không tự động thực thi lệnh; mọi lệnh đều cần người dùng xác nhận thủ công.
  * Chặn hoàn toàn các lệnh thuộc mức `blocked`.

#### Phạm vi triển khai

* Trong phạm vi (In-scope):
  * Giao diện TUI trên terminal hỗ trợ xem trước, sửa lệnh và duyệt lệnh.
  * Tự động thu thập ngữ cảnh: thư mục hiện tại, hệ điều hành, shell.
  * Tích hợp Ollama nội bộ để sinh và giải thích lệnh bằng tiếng Việt.
  * Phân loại an toàn 3 cấp độ (`safe`, `warning`, `blocked`) bằng regex.
  * Thực thi lệnh Bash trên máy và hiển thị kết quả (stdout, stderr, exit code).
  * Lưu và xem lại lịch sử thao tác từ tệp JSON.

* Ngoài phạm vi (Out-of-scope):
  * Không hỗ trợ các shell ngoài Bash (Zsh, Fish) hoặc Command Prompt / PowerShell thuần trên Windows.
  * Không tự sửa lệnh khi thực thi thất bại.
  * Không hỗ trợ chạy lệnh từ xa qua mạng (không hỗ trợ SSH).
  * Không kết nối với các dịch vụ Cloud AI thương mại (OpenAI, Anthropic, Google).

## 3. TỔNG QUAN YÊU CẦU

### 3.1. Danh sách các stakeholder

| Mã | Stakeholder | Mô tả |
| :---: | :--- | :--- |
| `STK-01` | Người dùng ít kinh nghiệm | Người dùng cuối cần nhập mô tả bằng ngôn ngữ tự nhiên để nhận lệnh Bash tương ứng mà không phải nhớ cú pháp. |
| `STK-02` | Lập trình viên nâng cao | Người dùng làm việc nhiều trên terminal; cần sinh lệnh nhanh, giải thích chi tiết cờ tham số, lưu lịch sử và quản lý bí danh lệnh. |
| `STK-03` | Giảng viên | Đánh giá tính khả thi, chất lượng kỹ thuật và mức độ hoàn thiện của đồ án. |
| `STK-04` | Nhóm phát triển | Thành viên nhóm thực hiện lập trình, viết kiểm thử và lập tài liệu kỹ thuật. |

### 3.2. Danh sách yêu cầu

#### 3.2.1. Yêu cầu chức năng

| User Story                                                                                                                           | Yêu cầu                                                                                 | Chi tiết                                                                                                                                                                             |
| :----------------------------------------------------------------------------------------------------------------------------------- | :-------------------------------------------------------------------------------------- | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **`US-01`**: Là người dùng, tôi muốn nhập mô tả tác vụ bằng ngôn ngữ tự nhiên để nhận lệnh Bash tương ứng.                           | • **FR-01: Tiếp nhận mô tả tự nhiên**<br><br>• **FR-02: Sinh lệnh Bash qua LLM cục bộ** | • TUI nhận câu mô tả từ người dùng.<br><br>• Hệ thống dùng mô hình LLM cục bộ (`qwen2.5-coder:3b` qua Ollama) để tạo lệnh Bash từ mô tả và ngữ cảnh. Lệnh sinh ra đúng cú pháp Bash. |
| **`US-02`**: Là người dùng, tôi muốn xem trước câu lệnh để kiểm tra trước khi chạy.                                                  | • **FR-03: Hiển thị câu lệnh trước khi thực thi**                                       | • TUI hiển thị lệnh Bash để người dùng rà soát trước khi chọn thực thi, giải thích hoặc hủy.                                                                                         |
| **`US-03`**: Là người dùng, tôi muốn hệ thống cảnh báo lệnh có nguy cơ gây hại để tránh mất dữ liệu hoặc hỏng hệ thống.              | • **FR-04: Phân loại mức độ an toàn**                                                   | • Hệ thống quét lệnh bằng tập quy tắc regex trước khi chạy, gán nhãn: `safe` (an toàn), `warning` (thay đổi hệ thống) hoặc `blocked` (lệnh nguy hiểm, bị chặn).                      |
| **`US-04`**: Là người dùng, tôi muốn tự tay xác nhận trước khi chạy lệnh để kiểm soát terminal.                                      | • **FR-05: Xác nhận trước khi thực thi**                                                | • Hệ thống yêu cầu xác nhận (`[Y/n]`) trước khi gửi lệnh sang Bash; không chạy lệnh nếu người dùng hủy hoặc lệnh ở mức `blocked`.                                                    |
| **`US-05`**: Là người dùng, tôi muốn xem giải thích chi tiết lệnh để hiểu rõ cấu trúc, cờ lệnh và đối số.                            | • **FR-06: Giải thích cú pháp và tham số**                                              | • Khi người dùng yêu cầu, hệ thống phân tích và hiển thị ý nghĩa câu lệnh, cờ tùy chọn và đối số đi kèm.                                                                             |
| **`US-06`**: Là người dùng, tôi muốn xem lại các lệnh đã chạy để tra cứu hoặc tái sử dụng.                                           | • **FR-07: Lưu trữ và hiển thị lịch sử**                                                | • Hệ thống tự động ghi nhận câu mô tả, lệnh, mốc thời gian, mức an toàn và kết quả chạy vào tệp JSON; cho phép tra cứu ở các phiên sau.                                              |
| **`US-07`**: Là người dùng, tôi muốn tạo bí danh (alias) cho các câu lệnh dài thường dùng.                                           | • **FR-08: Quản lý bí danh lệnh (Alias)**                                               | • Hệ thống cho phép đặt tên bí danh cho lệnh Bash, lưu vào tệp cấu hình cục bộ để gọi lại nhanh.                                                                                     |
| **`US-08`**: Là người dùng, tôi muốn hệ thống tự thu thập ngữ cảnh môi trường để lệnh sinh ra phù hợp với thư mục và shell hiện tại. | • **FR-09: Thu thập ngữ cảnh môi trường**                                               | • Hệ thống tự động đọc thư mục làm việc hiện tại (`pwd`), shell đang dùng và thông tin phân phối Linux để đưa vào prompt cho LLM.                                                    |
| **`US-09`**: Là người dùng, tôi muốn tìm kiếm nhanh trong lịch sử câu lệnh theo từ khóa gần đúng.                                    | • **FR-10: Tìm kiếm mờ trong lịch sử**                                                  | • Hệ thống hỗ trợ tìm kiếm gần đúng (fuzzy search) trên danh sách câu lệnh và mô tả cũ trong lịch sử.                                                                                |
| **`US-10`**: Là người dùng, tôi muốn tra cứu nhanh cú pháp lệnh qua tldr hoặc cheat.sh khi có mạng.                                  | • **FR-11: Tra cứu tài liệu lệnh trực tuyến**                                           | • Hệ thống hỗ trợ gửi truy vấn tới dịch vụ tldr/cheat.sh qua HTTP khi máy có kết nối Internet (tùy chọn mở rộng).                                                                    |

#### 3.2.2. Yêu cầu phi chức năng

| User Story | Yêu cầu | Chi tiết |
| :--- | :--- | :--- |
| **`US-NFR-01`**: Là người dùng, tôi muốn nhận kết quả phản hồi nhanh để không bị gián đoạn mạch công việc trên terminal. | • **NFR-01: Thời gian phản hồi sinh lệnh** | • Thời gian xử lý và trả về lệnh Bash đạt $\le$ 1 giây cho các yêu cầu đơn giản (liệt kê tệp, kiểm tra dung lượng đĩa) trên môi trường chuẩn.<br>• Phương pháp kiểm chứng: Đo thời gian từ lúc gửi yêu cầu đến khi hiển thị lệnh trên tập dữ liệu kiểm thử mẫu. |
| **`US-NFR-02`**: Là người dùng coi trọng quyền riêng tư, tôi muốn mọi tác vụ xử lý diễn ra trên máy để giữ an toàn dữ liệu và chạy được khi mất mạng. | • **NFR-02: Xử lý cục bộ (Local-first)** | • Toàn bộ quy trình sinh lệnh qua LLM và kiểm tra an toàn đều chạy nội bộ qua Ollama, không gửi dữ liệu hay đường dẫn ra bên ngoài.<br>• Phương pháp kiểm chứng: Giám sát lưu lượng mạng khi chạy ứng dụng để xác nhận không phát sinh kết nối Internet. |
| **`US-NFR-03`**: Là người dùng, tôi muốn hệ thống nhận diện chính xác các lệnh nguy hiểm để tránh xóa nhầm dữ liệu hoặc hỏng hệ điều hành. | • **NFR-03: Độ chính xác kiểm tra an toàn** | • Nhận diện đúng 100% các câu lệnh nằm trong tập quy tắc regex nguy hiểm định sẵn.<br>• Phương pháp kiểm chứng: Chạy kiểm thử tự động (unit/integration test) trên bộ dữ liệu mẫu chứa lệnh an toàn, cảnh báo và bị chặn. |
| **`US-NFR-04`**: Là người dùng, tôi muốn hệ thống không tự ý chạy lệnh để kiểm soát mọi thay đổi trên môi trường làm việc. | • **NFR-04: Kiểm soát quyền thực thi** | • Mọi câu lệnh đều cần người dùng xác nhận thủ công trước khi chuyển xuống shell; lệnh ở mức `blocked` bị vô hiệu hóa hoàn toàn nút chạy.<br>• Phương pháp kiểm chứng: Kiểm thử tích hợp với các trường hợp lệnh `safe`, `warning` và `blocked`. |
| **`US-NFR-05`**: Là lập trình viên Linux, tôi muốn công cụ tương thích tốt với môi trường Linux và Bash để không gặp lỗi cú pháp hay hiển thị. | • **NFR-05: Tương thích Linux và Bash** | • Ứng dụng chạy đúng trên các bản phân phối Linux phổ biến (Ubuntu, Debian, Fedora) với shell Bash tiêu chuẩn.<br>• Phương pháp kiểm chứng: Chạy kiểm thử trên Ubuntu, Debian và Fedora với shell Bash mặc định. |
| **`US-NFR-06`**: Là người dùng, tôi muốn lịch sử thao tác và cấu hình được lưu dưới định dạng tệp chuẩn để dễ tra cứu hoặc sao lưu. | • **NFR-06: Lưu trữ dữ liệu có cấu trúc** | • Lịch sử thao tác và cấu hình được ghi vào tệp JSON trên máy theo định dạng rõ ràng.<br>• Phương pháp kiểm chứng: Kiểm tra tệp JSON trên đĩa và xác minh khả năng đọc ghi dữ liệu sau khi khởi động lại ứng dụng. |
| **`US-NFR-07`**: Là người dùng, tôi muốn ứng dụng xử lý tốt các tình huống lỗi để không bị thoát đột ngột khi mất kết nối hoặc chạy lệnh sai. | • **NFR-07: Khả năng chịu lỗi và phục hồi** | • Khi gặp lỗi kết nối LLM, lỗi đọc ghi tệp hoặc lỗi thực thi lệnh Bash, hệ thống bắt ngoại lệ, hiển thị thông báo rõ ràng và tiếp tục hoạt động.<br>• Phương pháp kiểm chứng: Kiểm thử các trường hợp ngoại lệ (mất kết nối Ollama, tệp bị khóa quyền ghi, lệnh Bash trả về mã thoát khác 0). |
| **`US-NFR-08`**: Là nhà phát triển dự án, tôi muốn mã nguồn được tách module rõ ràng để thuận tiện bảo trì, mở rộng và viết kiểm thử tự động. | • **NFR-08: Khả năng bảo trì và kiểm thử** | • Mã nguồn được chia thành các module độc lập (giao diện TUI, pipeline LLM, kiểm tra an toàn, lưu trữ dữ liệu), có tài liệu và bộ kiểm thử tự động bằng `pytest`.<br>• Phương pháp kiểm chứng: Rà soát mã nguồn (code review) và đo độ bao phủ kiểm thử bằng framework `pytest`. |

## 4. ĐẶC TẢ YÊU CẦU

### 4.1. Sơ đồ Use Case tổng thể

Sơ đồ use case tổng thể của EZcli trên nền tảng Linux và Bash, sử dụng Ollama cục bộ:

![Sơ đồ Use Case tổng thể hệ thống EZcli](EZcli_uc_tongthe.svg)

#### Danh sách tác nhân

| Tác nhân | Phân loại | Mô tả vai trò |
| :--- | :--- | :--- |
| **Người dùng** | Tác nhân chính | Thao tác trên giao diện TUI: nhập mô tả tự nhiên, xem trước kết quả, xem giải thích, xác nhận chạy lệnh, quản lý lịch sử và alias. |
| **Local LLM (Ollama)** | Tác nhân phụ | Dịch vụ AI chạy cục bộ qua Ollama (mô hình `qwen2.5-coder:3b`), tiếp nhận prompt kèm ngữ cảnh để sinh câu lệnh Bash hoặc giải thích câu lệnh. |
| **Hệ điều hành Linux (Bash)** | Tác nhân phụ | Môi trường hệ điều hành và shell thực thi các câu lệnh an toàn khi người dùng xác nhận, trả về mã thoát (exit code), stdout và stderr. |
| **tldr / cheat.sh** | Tác nhân phụ | Dịch vụ tra cứu cú pháp và tài liệu lệnh từ xa qua HTTP khi có mạng (chức năng mở rộng). |

#### Ghi chú quan hệ giữa các Use Case

Các quan hệ `extend` trên sơ đồ được giải thích chi tiết theo bảng dưới đây:

| Loại | Use Case gốc | Use Case được mở rộng | Lý do chọn quan hệ này; với extend, ghi rõ điều kiện |
| :--- | :--- | :--- | :--- |
| `extend` | **Sinh và thực thi câu lệnh** | Giải thích câu lệnh | • **Điều kiện kích hoạt:** Người dùng chọn chức năng "Giải thích" tại màn hình xem trước câu lệnh.<br>• **Lý do:** Giúp người dùng phân tích cú pháp, hiểu rõ cờ lệnh và đối số trước khi chạy; Use Case gốc vẫn hoàn chỉnh trọn vẹn nếu người dùng không yêu cầu giải thích. |
| `extend` | **Xem lịch sử thao tác** | Tìm kiếm mờ trong lịch sử | • **Điều kiện kích hoạt:** Người dùng nhập từ khóa vào ô tìm kiếm trên màn hình xem lịch sử.<br>• **Lý do:** Hỗ trợ lọc nhanh danh sách các lệnh cũ khi có nhiều bản ghi; nếu người dùng duyệt danh sách theo thứ tự thông thường thì luồng mở rộng này không kích hoạt. |

---

### 4.2. Đặc tả Use Case chi tiết

#### 4.2.1. Đặc tả Use Case 1: Sinh và thực thi câu lệnh (UC01)

| Mục | Nội dung đặc tả |
| :--- | :--- |
| **Mã và tên** | **UC01 - Sinh và thực thi câu lệnh** |
| **Mô tả tóm tắt** | Cho phép người dùng nhập yêu cầu bằng ngôn ngữ tự nhiên. Hệ thống tự động thu thập ngữ cảnh môi trường (thư mục, shell, thông tin Linux), gọi mô hình AI cục bộ qua Ollama để sinh câu lệnh Bash, kiểm tra an toàn theo biểu thức chính quy (regex), hiển thị cho người dùng xem trước (kèm nhãn mức độ rủi ro và giải thích cú pháp nếu cần), và chỉ thực thi qua Bash sau khi người dùng xác nhận thủ công, đồng thời lưu nhật ký kết quả vào tệp lịch sử. |
| **Actor chính** | Người dùng |
| **Actor phụ** | Local LLM (Ollama), Hệ điều hành Linux (Bash) |
| **Kích hoạt** | Người dùng nhập mô tả tác vụ vào ô nhập liệu trên giao diện TUI và nhấn phím Enter. |
| **Tiền điều kiện** | 1. Ứng dụng EZcli đang chạy và giao diện TUI ở trạng thái sẵn sàng tiếp nhận thao tác.<br>2. Dịch vụ Ollama đang hoạt động trên máy (`http://localhost:11434`) và đã nạp sẵn mô hình `qwen2.5-coder:3b`.<br>3. Môi trường thực thi là hệ điều hành Linux với shell mặc định là Bash. |
| **Hậu điều kiện (thành công)** | 1. Câu lệnh Bash được sinh chính xác, phân loại an toàn hợp lệ, được người dùng xác nhận và thực thi thành công qua tiến trình con `bash -c`.<br>2. Toàn bộ kết quả đầu ra (stdout, stderr) cùng mã thoát (exit code) hiển thị đầy đủ trên màn hình giao diện.<br>3. Hệ thống ghi nhận bản ghi thao tác vào tệp lịch sử. |
| **Hậu điều kiện (thất bại)** | 1. Không có câu lệnh nào được chuyển xuống hệ điều hành để thực thi.<br>2. Môi trường hệ điều hành và các tệp dữ liệu được giữ nguyên vẹn, không phát sinh thay đổi ngoài ý muốn.<br>3. Giao diện hiển thị thông báo lỗi hoặc lý do hủy bỏ, sau đó đưa con trỏ về lại ô nhập liệu để sẵn sàng nhận yêu cầu mới. |
| **Luồng chính** | 1. **Người dùng** nhập mô tả yêu cầu tác vụ bằng ngôn ngữ tự nhiên vào ô nhập liệu trên giao diện TUI.<br>2. **Người dùng** nhấn phím Enter để kích hoạt luồng xử lý.<br>3. **Hệ thống** tự động thu thập ngữ cảnh môi trường cục bộ gồm đường dẫn thư mục hiện tại (`pwd`), tên shell (`bash`) và thông tin phiên bản Linux để phục vụ quá trình sinh lệnh.<br>4. **Hệ thống** kết hợp ngữ cảnh và mô tả thành prompt chuẩn hóa, gửi yêu cầu suy luận tới dịch vụ Ollama cục bộ (`http://localhost:11434`).<br>5. **Hệ thống** tiếp nhận phản hồi từ Ollama và trích xuất câu lệnh Bash tương ứng.<br>6. **Hệ thống** thực hiện bước kiểm tra an toàn nội bộ, đối chiếu câu lệnh với tập quy tắc biểu thức chính quy (regex) định sẵn.<br>7. **Hệ thống** xác định câu lệnh ở mức an toàn (`SAFE`).<br>8. **Hệ thống** hiển thị câu lệnh lên màn hình kèm nhãn an toàn (`SAFE`) và ba lựa chọn hành động: Thực thi, Giải thích, Hủy.<br>9. **Người dùng** chọn hành động Thực thi.<br>10. **Hệ thống** hiển thị hộp thoại yêu cầu người dùng xác nhận lại trước khi chuyển lệnh xuống shell.<br>11. **Người dùng** chọn xác nhận đồng ý thực thi.<br>12. **Hệ thống** chuyển câu lệnh tới tiến trình con `bash -c` của hệ điều hành Linux để chạy trực tiếp trên máy.<br>13. **Hệ thống** thu nhận luồng xuất chuẩn (stdout), luồng lỗi chuẩn (stderr) cùng mã thoát (exit code) từ hệ điều hành và hiển thị lên khung kết quả.<br>14. **Hệ thống** tự động ghi nhận bản ghi nhật ký (mô tả yêu cầu, câu lệnh sinh ra, thời gian thực hiện, mức an toàn, mã thoát) vào tệp lịch sử cục bộ. Use case kết thúc thành công. |
| **Luồng thay thế** | • **6a. Câu lệnh ở mức cảnh báo rủi ro (`WARNING`):**<br>&nbsp;&nbsp;&nbsp;&nbsp;6a.1. Tại bước 6, hệ thống phát hiện câu lệnh có nguy cơ thay đổi quyền hạn hoặc tệp cấu hình (ví dụ: `chmod 777`, sửa tệp hệ thống).<br>&nbsp;&nbsp;&nbsp;&nbsp;6a.2. Hệ thống hiển thị nhãn cảnh báo rủi ro (`WARNING`) và nêu chi tiết nguy cơ tiềm ẩn.<br>&nbsp;&nbsp;&nbsp;&nbsp;6a.3. Người dùng chọn Thực thi; hệ thống hiển thị cảnh báo với mức độ nhấn mạnh hơn tại hộp thoại xác nhận.<br>&nbsp;&nbsp;&nbsp;&nbsp;6a.4. Người dùng chọn xác nhận; hệ thống tiếp tục từ bước 12 của luồng chính.<br><br>• **8a. Người dùng yêu cầu giải thích câu lệnh:**<br>&nbsp;&nbsp;&nbsp;&nbsp;8a.1. Tại bước 8, người dùng chọn chức năng Giải thích (thực hiện use case mở rộng `Giải thích câu lệnh`).<br>&nbsp;&nbsp;&nbsp;&nbsp;8a.2. Hệ thống gửi yêu cầu tới mô hình AI để phân tích cú pháp, ý nghĩa từng cờ lệnh và đối số.<br>&nbsp;&nbsp;&nbsp;&nbsp;8a.3. Hệ thống hiển thị bảng phân tích chi tiết trên giao diện.<br>&nbsp;&nbsp;&nbsp;&nbsp;8a.4. Người dùng xem xong, đóng khung giải thích và quay lại bước 8 để lựa chọn Thực thi hoặc Hủy.<br><br>• **8b. Người dùng hủy thực thi câu lệnh:**<br>&nbsp;&nbsp;&nbsp;&nbsp;8b.1. Tại bước 8 hoặc bước 10, người dùng chọn hủy bỏ thao tác.<br>&nbsp;&nbsp;&nbsp;&nbsp;8b.2. Hệ thống dừng tiến trình, không gửi lệnh xuống shell Bash.<br>&nbsp;&nbsp;&nbsp;&nbsp;8b.3. Hệ thống đưa con trỏ về lại ô nhập liệu ban đầu. Use case kết thúc ở trạng thái hủy bỏ. |
| **Luồng ngoại lệ** | • **4a. Mất kết nối hoặc quá thời gian chờ với dịch vụ Ollama:**<br>&nbsp;&nbsp;&nbsp;&nbsp;4a.1. Tại bước 4, hệ thống không thể kết nối tới cổng `11434` hoặc dịch vụ Ollama không phản hồi trong thời gian quy định (timeout).<br>&nbsp;&nbsp;&nbsp;&nbsp;4a.2. Hệ thống bắt ngoại lệ, hiển thị thông báo lỗi rõ ràng: *"Không thể kết nối đến dịch vụ Ollama. Vui lòng kiểm tra tiến trình trên máy."*<br>&nbsp;&nbsp;&nbsp;&nbsp;4a.3. Hệ thống giữ giao diện ổn định, cho phép người dùng thử lại. Use case kết thúc thất bại.<br><br>• **6b. Câu lệnh thuộc danh mục nguy hiểm bị cấm (`BLOCKED`):**<br>&nbsp;&nbsp;&nbsp;&nbsp;6b.1. Tại bước 6, hệ thống phát hiện câu lệnh chứa hành vi phá hủy hệ thống nghiêm trọng (như xóa thư mục gốc `rm -rf /`, ghi đè ổ đĩa `/dev/sda`, định dạng đĩa `mkfs`).<br>&nbsp;&nbsp;&nbsp;&nbsp;6b.2. Hệ thống hiển thị nhãn cảnh báo bị chặn (`BLOCKED`), nêu rõ nguyên nhân nguy hiểm và vô hiệu hóa chức năng Thực thi.<br>&nbsp;&nbsp;&nbsp;&nbsp;6b.3. Người dùng chỉ có thể xem, yêu cầu giải thích hoặc chọn Hủy. Use case kết thúc ở trạng thái bị chặn.<br><br>• **12a. Câu lệnh thực thi bị lỗi runtime trên hệ điều hành (Exit code khác 0):**<br>&nbsp;&nbsp;&nbsp;&nbsp;12a.1. Tại bước 12, tiến trình `bash -c` chạy thất bại do thiếu tệp, thiếu quyền hạn hoặc cú pháp không hợp lệ lúc chạy.<br>&nbsp;&nbsp;&nbsp;&nbsp;12a.2. Hệ thống bắt luồng stderr cùng mã thoát lỗi, hiển thị chi tiết lên khung kết quả để người dùng nhận biết.<br>&nbsp;&nbsp;&nbsp;&nbsp;12a.3. Hệ thống ghi nhận trạng thái thực thi thất bại vào tệp lịch sử mà không làm ứng dụng bị thoát đột ngột. Use case kết thúc. |
| **Quy tắc nghiệp vụ** | • **BR-01 (Kiểm soát thực thi bắt buộc):** Mọi câu lệnh sinh ra bắt buộc phải có xác nhận chủ động bằng thao tác bấm phím của người dùng trước khi chuyển xuống shell Bash.<br>• **BR-02 (Phân cấp mức độ an toàn):** Câu lệnh phải được phân loại vào đúng 1 trong 3 mức: `SAFE` (cho phép chạy sau xác nhận), `WARNING` (bắt buộc cảnh báo nguy cơ trước khi xác nhận), `BLOCKED` (vô hiệu hóa nút thực thi, tuyệt đối không có ngoại lệ ghi đè).<br>• **BR-03 (Bảo toàn dữ liệu cục bộ):** Không gửi bất kỳ dữ liệu đường dẫn thư mục, tên tệp hay prompt của người dùng ra ngoài môi trường máy cá nhân. |
| **Yêu cầu phi chức năng** | • **NFR-01 (Hiệu năng):** Thời gian thu thập ngữ cảnh và sinh lệnh đạt $\le$ 1 giây cho các tác vụ thông thường trên môi trường tham chiếu.<br>• **NFR-02 (Xử lý cục bộ):** 100% quy trình chạy nội bộ qua Ollama, bảo đảm quyền riêng tư và vận hành ngoại tuyến.<br>• **NFR-03 & NFR-04 (An toàn thực thi):** Độ chính xác nhận diện quy tắc nguy hiểm đạt 100%; khóa cứng lệnh `BLOCKED`.<br>• **NFR-05 (Tính tương thích):** Chạy ổn định trên shell Bash của các bản phân phối Linux phổ biến (Ubuntu, Debian, Fedora). |
| **Include, extend** | • **Include:** Không có .<br>• **Extend:** UC-Giải thích câu lệnh (điểm mở rộng tại bước 8, điều kiện: người dùng chọn "Giải thích"). |

---

#### 4.2.2. Đặc tả Use Case 2: Xem lịch sử thao tác (UC02)

| Mục | Nội dung đặc tả |
| :--- | :--- |
| **Mã và tên** | **UC02 - Xem lịch sử thao tác** |
| **Mô tả tóm tắt** | Cho phép người dùng tra cứu toàn bộ các bản ghi câu lệnh đã thực thi trong quá khứ, xem chi tiết nhật ký đầu ra (stdout, stderr, mã thoát) của từng lần chạy và nạp lại câu lệnh cũ vào ô nhập liệu chính để tái sử dụng hoặc chỉnh sửa. |
| **Actor chính** | Người dùng |
| **Actor phụ** | Không có (hệ thống đọc trực tiếp tệp dữ liệu cục bộ). |
| **Kích hoạt** | Người dùng nhập lệnh `/history` hoặc nhấn phím tắt mở màn hình Lịch sử trên giao diện TUI. |
| **Tiền điều kiện** | 1. Ứng dụng EZcli đang chạy bình thường.<br>2. Ứng dụng có quyền đọc tệp dữ liệu lịch sử cục bộ . |
| **Hậu điều kiện (thành công)** | 1. Danh sách các bản ghi lịch sử hiển thị đầy đủ trên giao diện theo thứ tự thời gian mới nhất.<br>2. Người dùng xem được toàn bộ chi tiết kết quả chạy của bản ghi đã chọn (hoặc nạp thành công câu lệnh cũ vào ô nhập liệu chính để chạy lại). |
| **Hậu điều kiện (thất bại)** | 1. Tệp lịch sử trên đĩa không bị thay đổi hoặc sai lệch cấu trúc JSON.<br>2. Giao diện hiển thị thông báo trạng thái phù hợp (ví dụ: thông báo lịch sử rỗng) và duy trì hoạt động ổn định. |
| **Luồng chính** | 1. **Người dùng** chọn chức năng Lịch sử bằng phím tắt hoặc nhập lệnh `/history` trên giao diện TUI.<br>2. **Hệ thống** đọc dữ liệu các bản ghi thao tác từ tệp `history` trên ổ đĩa.<br>3. **Hệ thống** hiển thị danh sách các bản ghi lịch sử theo thứ tự thời gian mới nhất (gồm: mốc thời gian, mô tả yêu cầu, câu lệnh sinh ra, mức an toàn, mã thoát).<br>4. **Người dùng** sử dụng các phím mũi tên để di chuyển con trỏ và chọn một bản ghi mong muốn.<br>5. **Hệ thống** hiển thị chi tiết nhật ký thực thi tương ứng (toàn bộ kết quả stdout, stderr và mã thoát của lần chạy đó).<br>6. **Người dùng** chọn chức năng nạp câu lệnh cũ vào ô nhập liệu chính trên màn hình chính.<br>7. **Hệ thống** đưa câu lệnh vào ô nhập liệu và chuyển con trỏ về màn hình chính để người dùng chỉnh sửa hoặc chạy lại. Use case kết thúc thành công. |
| **Luồng thay thế** | • **4a. Tìm kiếm mờ trong lịch sử thao tác:**<br>&nbsp;&nbsp;&nbsp;&nbsp;4a.1. Tại bước 4, người dùng nhập từ khóa tìm kiếm vào ô lọc trên màn hình lịch sử (thực hiện use case mở rộng `Tìm kiếm mờ trong lịch sử`).<br>&nbsp;&nbsp;&nbsp;&nbsp;4a.2. Hệ thống tự động lọc danh sách theo thuật toán tìm kiếm gần đúng trên cả nội dung mô tả lẫn câu lệnh.<br>&nbsp;&nbsp;&nbsp;&nbsp;4a.3. Hệ thống cập nhật tức thì danh sách kết quả khớp với từ khóa để người dùng tiếp tục lựa chọn từ bước 4. |
| **Luồng ngoại lệ** | • **2a. Tệp lịch sử chưa tồn tại hoặc rỗng:**<br>&nbsp;&nbsp;&nbsp;&nbsp;2a.1. Tại bước 2, hệ thống kiểm tra và nhận diện tệp `.ezcli_history.json` chưa được khởi tạo (lần đầu khởi chạy ứng dụng).<br>&nbsp;&nbsp;&nbsp;&nbsp;2a.2. Hệ thống tự động tạo tệp JSON rỗng mới với định dạng mảng rỗng hợp lệ.<br>&nbsp;&nbsp;&nbsp;&nbsp;2a.3. Hệ thống hiển thị thông báo trên màn hình: *"Chưa có lịch sử thao tác nào được ghi nhận."* và giữ giao diện sẵn sàng. Use case kết thúc. |
| **Quy tắc nghiệp vụ** | • **BR-04 (Giới hạn lưu trữ lịch sử):** Tệp lịch sử lưu trữ tối đa 1.000 bản ghi gần nhất theo cơ chế xoay vòng FIFO (bản ghi cũ nhất tự động được dọn dẹp khi vượt ngưỡng). |
| **Yêu cầu phi chức năng** | • **NFR-06 (Chuẩn hóa lưu trữ dữ liệu):** Dữ liệu lịch sử được tổ chức dưới định dạng JSON chuẩn RFC 8259, có cấu trúc rõ ràng, dễ đọc và dễ sao lưu.<br>• **NFR-07 (Độ tin cậy và khôi phục lỗi):** Trường hợp tệp JSON bị hỏng cấu trúc hoặc bị khóa quyền truy cập, hệ thống có cơ chế xử lý ngoại lệ an toàn, phát cảnh báo cho người dùng và không làm sập ứng dụng. |
| **Include, extend** | • **Extend:** UC-Tìm kiếm mờ trong lịch sử (điểm mở rộng tại bước 4, điều kiện: người dùng nhập từ khóa tìm kiếm). |

---

#### 4.2.3. Đặc tả Use Case 3: Xem cấu hình alias (UC03)

| Mục | Nội dung đặc tả |
| :--- | :--- |
| **Mã và tên** | **UC03 - Xem cấu hình alias** |
| **Mô tả tóm tắt** | Cho phép người dùng tạo mới, xem danh sách, chỉnh sửa, kiểm tra trùng lặp và lưu trữ các tên gợi nhớ (alias) cho các câu lệnh Bash dài hoặc phức tạp thường dùng, lưu trữ lâu dài dưới dạng tệp JSON trên máy. |
| **Actor chính** | Người dùng |
| **Actor phụ** | Không có (hệ thống xử lý trực tiếp trên tệp cấu hình cục bộ). |
| **Kích hoạt** | Người dùng chuyển sang màn hình Quản lý alias trên giao diện TUI (bằng phím tắt hoặc thanh điều hướng). |
| **Tiền điều kiện** | 1. Ứng dụng EZcli đang hoạt động bình thường.<br>2. Ứng dụng có quyền đọc và ghi trên tệp cấu hình alias cục bộ. |
| **Hậu điều kiện (thành công)** | 1. Cặp tên alias và câu lệnh Bash tương ứng được lưu hợp lệ vào tệp JSON trên ổ đĩa.<br>2. Danh sách alias trên giao diện được cập nhật tức thì và sẵn sàng gọi lại trong các phiên làm việc tiếp theo. |
| **Hậu điều kiện (thất bại)** | 1. Tệp cấu hình alias trên đĩa được giữ nguyên trạng, không bị ghi đè hoặc hỏng cấu trúc.<br>2. Dữ liệu tên alias hoặc lệnh đang nhập dở được giữ tạm trên bộ nhớ RAM để người dùng không bị mất thao tác.<br>3. Giao diện hiển thị thông báo lỗi cụ thể và duy trì hoạt động ổn định. |
| **Luồng chính** | 1. **Người dùng** chuyển sang màn hình quản lý alias trên giao diện TUI.<br>2. **Hệ thống** đọc dữ liệu danh mục alias hiện có từ tệp cấu hình JSON và hiển thị danh sách lên màn hình.<br>3. **Người dùng** chọn chức năng tạo mới alias.<br>4. **Người dùng** nhập tên alias mong muốn (ví dụ: `findpy`) và câu lệnh Bash tương ứng (ví dụ: `find . -name "*.py" -type f`).<br>5. **Hệ thống** kiểm tra tính hợp lệ của tên alias (không chứa khoảng trắng, không chứa ký tự đặc biệt) và kiểm tra cú pháp câu lệnh.<br>6. **Hệ thống** ghi cặp tên alias và câu lệnh vào cấu trúc dữ liệu và lưu xuống tệp JSON cục bộ trên đĩa.<br>7. **Hệ thống** cập nhật lại danh sách hiển thị trên giao diện và hiển thị thông báo: *"Tạo alias thành công!"*. Use case kết thúc thành công. |
| **Luồng thay thế** | • **5a. Tên alias bị trùng lặp với tên đã tồn tại:**<br>&nbsp;&nbsp;&nbsp;&nbsp;5a.1. Tại bước 5, hệ thống phát hiện tên alias đã tồn tại trong danh mục cấu hình.<br>&nbsp;&nbsp;&nbsp;&nbsp;5a.2. Hệ thống hiển thị hộp thoại cảnh báo: *"Tên alias này đã tồn tại. Bạn có muốn ghi đè lên câu lệnh cũ không?"*.<br>&nbsp;&nbsp;&nbsp;&nbsp;5a.3. Người dùng chọn Ghi đè; hệ thống tiếp tục bước 6 để lưu giá trị câu lệnh mới cho alias này.<br>&nbsp;&nbsp;&nbsp;&nbsp;5a.4. Nếu người dùng chọn Hủy; hệ thống giữ nguyên nội dung cũ và đưa con trỏ về ô nhập tên alias để người dùng đổi tên khác. |
| **Luồng ngoại lệ** | • **6a. Lỗi quyền ghi tệp dữ liệu hoặc đầy ổ đĩa (I/O Error):**<br>&nbsp;&nbsp;&nbsp;&nbsp;6a.1. Tại bước 6, hệ điều hành từ chối thao tác ghi tệp JSON do thiếu quyền truy cập (Permission Denied) hoặc ổ đĩa đã đầy.<br>&nbsp;&nbsp;&nbsp;&nbsp;6a.2. Hệ thống bắt ngoại lệ I/O, hiển thị hộp thoại thông báo lỗi chi tiết trên màn hình thay vì làm thoát ứng dụng.<br>&nbsp;&nbsp;&nbsp;&nbsp;6a.3. Hệ thống lưu tạm dữ liệu phiên làm việc trong bộ nhớ RAM để người dùng không bị mất cấu hình vừa nhập. Use case kết thúc thất bại. |
| **Quy tắc nghiệp vụ** | • **BR-05 (Quy chuẩn định danh alias):** Tên alias phải viết liền, chỉ bao gồm chữ cái, chữ số, dấu gạch dưới (`_`) hoặc gạch ngang (`-`), không trùng với các lệnh sẵn có trong hệ điều hành Linux (như `ls`, `cd`, `rm`). |
| **Yêu cầu phi chức năng** | • **NFR-06 (Chuẩn hóa lưu trữ dữ liệu):** Cấu hình alias được tổ chức dưới định dạng JSON chuẩn RFC 8259, có cấu trúc rõ ràng, dễ đọc và dễ sao lưu.<br>• **NFR-07 (Độ tin cậy và khôi phục lỗi):** Khi tệp JSON bị hỏng cấu trúc hoặc bị khóa quyền truy cập, hệ thống có cơ chế xử lý ngoại lệ an toàn, phát cảnh báo cho người dùng và không làm sập ứng dụng.<br>• **NFR-08 (Khả năng bảo trì và kiểm thử):** Module quản lý alias được đóng gói độc lập, có tài liệu và ca kiểm thử tự động với `pytest`. |
| **Include, extend** | Không có quan hệ include hoặc extend trực tiếp. |

---

### 4.3. Bảng ánh xạ Use Case và Yêu cầu chức năng

| Mã Use Case | Tên Use Case | Đáp ứng Yêu cầu chức năng (FR) | Đáp ứng Yêu cầu phi chức năng (NFR) |
| :---: | :--- | :--- | :--- |
| **`UC01`** | **Sinh và thực thi câu lệnh** | `FR-01`, `FR-02`, `FR-03`, `FR-04`, `FR-05`, `FR-06`, `FR-09` | `NFR-01`, `NFR-02`, `NFR-03`, `NFR-04`, `NFR-05` |
| **`UC02`** | **Xem lịch sử thao tác** | `FR-07`, `FR-10` | `NFR-06`, `NFR-07` |
| **`UC03`** | **Xem cấu hình alias** | `FR-08` | `NFR-06`, `NFR-07`, `NFR-08` |

## 5. BẢN MẪU (PROTOTYPE)

### 5.1. Màn hình nhận yêu cầu

Màn hình giao diện TUI khởi đầu phiên làm việc hiển thị đường dẫn thư mục hiện tại trên môi trường WSL/Linux, cung cấp khung nhập liệu cùng các phím tắt điều hướng nhằm tiếp nhận mô tả tác vụ từ người dùng để hệ thống xử lý và chuyển đổi thành câu lệnh Bash tương ứng.

![Màn hình giao diện nhập câu lệnh](TUI_screenshot/Giao_dien_nhap_lenh.png)

---

### 5.2. Màn hình gợi ý lệnh hệ thống

Màn hình menu tự động gợi ý xuất hiện khi người dùng gõ ký tự `/` tại ô nhập liệu, hiển thị danh sách các lệnh hệ thống có sẵn như `/history` kèm mô tả chức năng ngắn gọn nhằm giúp người dùng nhanh chóng truy cập các tiện ích quản lý mà không cần ghi nhớ chính xác cú pháp.

![Màn hình gợi ý slash command](TUI_screenshot/slash_command.png)

---

### 5.3. Màn hình xem trước câu lệnh an toàn

Màn hình rà soát lệnh hoàn tất quá trình phân tích và được bộ lọc kiểm tra an toàn đánh giá ở mức an toàn, hiển thị rõ câu lệnh Bash được sinh ra `ls` với định dạng màu xanh lá giúp người dùng nhận biết câu lệnh có an toàn không trước khi quyết định thực thi.

![Hiển thị câu lệnh an toàn (SAFE)](TUI_screenshot/Hien_thi_lenh_SAFE.png)

---

### 5.4. Màn hình cảnh báo lệnh rủi ro

Màn hình phản hồi khi hệ thống phát hiện câu lệnh có khả năng tác động đến cấu trúc hệ thống hoặc tệp tin, hiển thị câu lệnh `sudo apt update && sudo apt upgrade -y` bằng màu vàng để cảnh báo trước cho người dùng phải thận trọng nhưng vẫn cho phép tiếp tục thực thi.

![Hiển thị câu lệnh có rủi ro (WARNING)](TUI_screenshot/Hien_thi_lenh_WARNING.png)

---

### 5.5. Màn hình cảnh báo và chặn câu lệnh nguy hiểm

Đối với các yêu cầu tạo ra câu lệnh có khả năng phá hỏng hệ thống hoặc xóa dữ liệu nghiêm trọng, bộ kiểm tra an toàn sẽ gắn nhãn rủi ro cao và cảnh báo cho người dùng. Màn hình sẽ hiển thị câu lệnh `rm -rf *` được tô màu đỏ.

![Hiển thị câu lệnh nguy hiểm bị chặn (BLOCKED)](TUI_screenshot/Hien_thi_lenh_BLOCKED.png)

Khi người dùng chạy câu lệnh đã bị đánh dấu nguy hiểm, màn hình sẽ hiển thị cảnh báo rõ ràng `Lệnh bị chặn và không thể thực thi` và từ chối thực thi lệnh nhằm ngăn chặn tuyệt đối các thao tác phá hoại và bảo đảm an toàn cho hệ thống.

### ![Giao diện chặn thực thi câu lệnh](TUI_screenshot/Chan_lenh.png)

### 5.6. Màn hình giải thích chi tiết cú pháp câu lệnh

Màn hình phân tích chi tiết lệnh khi người dùng chọn tùy chọn tìm hiểu thêm `([D]escribe)`, cung cấp bản giải thích tiếng Việt rõ ràng về ý nghĩa lệnh, các tham số đi kèm cùng ví dụ minh họa thực tế nhằm hỗ trợ người dùng hiểu rõ bản chất câu lệnh thay vì thực thi thụ động.

![Giao diện giải thích câu lệnh chi tiết](TUI_screenshot/Giai_thich_lenh.png)

---

### 5.7. Màn hình xem lịch sử thao tác

Lịch sử thao tác của người dùng được gọi qua lệnh hệ thống `/history`, liệt kê danh sách các mốc thời gian, câu lệnh đã chạy, mức an toàn và mã thoát của các phiên làm việc trước giúp người dùng dễ dàng tra cứu, kiểm tra lại trạng thái hoặc tái sử dụng nhanh chóng các câu lệnh cũ.

![Giao diện xem lịch sử thao tác](TUI_screenshot/Man_hinh_History.png)

---

### 5.8. Màn hình xác nhận trước khi thực thi câu lệnh

Hộp thoại kiểm soát bước đệm trước khi tiến hành chuyển lệnh xuống tiến trình con của hệ điều hành, đưa ra câu hỏi xác nhận "Bạn có chắc muốn thực thi lệnh này?" kèm tên lệnh (ls) và mức an toàn nhằm đảm bảo nguyên tắc kiểm soát thủ công tuyệt đối trước khi chạy.

![Giao diện xác nhận thực thi câu lệnh](TUI_screenshot/Man_hinh_xac_thuc.png)

---

### 5.9. Màn hình hiển thị kết quả thực thi câu lệnh

Màn hình hiển thị kết quả thực thi phản hồi sau khi lệnh Bash hoàn thành tiến trình chạy trên hệ thống, cung cấp thông tin trạng thái, mã thoát cùng kết quả mà câu lệnh đã thực thi như danh sách tệp tin và tự động lưu vào tệp lịch sử cục bộ.

![Giao diện hiển thị kết quả thực thi](TUI_screenshot/Ket_qua_thuc_thi.png)
