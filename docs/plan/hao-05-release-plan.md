# Kế hoạch thực thi HAO-05 — Nghiệm thu và release candidate

> Các bước dùng checkbox để theo dõi. Khi triển khai, dùng `superpowers:executing-plans` hoặc `superpowers:subagent-driven-development`.

**Mục tiêu.** Bàn giao release candidate README đủ để cài và chạy, và kịch bản demo UC01–UC03 đã diễn tập.

**Cách thực hiện.** Chốt bản tích hợp, chạy lại kiểm tra offline, nghiệm thu PA04 và đo PA01 trên Ollama thật. Hoàn thiện tài liệu dựa trên kết quả rồi xác minh lại bản đã merge.

**Môi trường.** Linux + Bash, Python 3.12+, uv, Textual, Ollama cục bộ với `qwen2.5-coder:3b`.

**Đặc tả.** [HAO-05 #41](https://github.com/NguyenDuyHao-cheems/EZcli/issues/41) (hạn 26/12/2026 ICT), [implementation plan](implement_plan.md), [PA01](../PA/PA01.md) §4.3, §4.6 và §7, [PA04](../PA/PA04_Nhom09.md) §2.2, [quy trình task](task_workflow.md).

## Điểm xuất phát và phạm vi thay đổi

Nhánh `hao05` được tạo từ `dev` đã cập nhật. Issue #41 ở `status:todo` khi lập kế hoạch. Cả bốn dependency trên GitHub đã đóng với lý do completed.

| Phụ thuộc | Đầu vào đã tích hợp |
| --- | --- |
| [HAO-04 #33](https://github.com/NguyenDuyHao-cheems/EZcli/issues/33) | CommandService và một nguồn lịch sử, PR #49 |
| [HA-05 #38](https://github.com/NguyenDuyHao-cheems/EZcli/issues/38) | Kiểm thử TC-05/06/08, PR #54 |
| [HANH-05 #39](https://github.com/NguyenDuyHao-cheems/EZcli/issues/39) | Evidence offline TC-03/07/09 tại #46, đối chiếu lại trên candidate |
| [DUONG-05 #40](https://github.com/NguyenDuyHao-cheems/EZcli/issues/40) | Kiểm thử TC-01/02/04/10 và demo, PR #55 |

| Vị trí | Việc thực hiện |
| --- | --- |
| `README.md` | Cập nhật hướng dẫn sử dụng và kiểm tra đã xác minh |
| `docs/plan/demo_script.md` | Hoàn thiện kịch bản hiện có, chạy thử trên candidate |
| `tests/test_e2e_uc01.py`, `tests/test_history_integration.py`, `tests/test_execution.py`, `tests/unit/test_alias_ui.py` | Chạy lại bộ kiểm thử đã có |
| `scripts/benchmark_generation.py` | Script đo NFR-01 có thể chạy lại và xuất CSV |
| [PA matrix #46](https://github.com/NguyenDuyHao-cheems/EZcli/issues/46), [bug register #47](https://github.com/NguyenDuyHao-cheems/EZcli/issues/47) | Ghi kết quả và liên kết PR cùng blocker |

## 1. Chốt bản tích hợp và chạy kiểm tra chất lượng thủ công

- [x] Khi bắt đầu triển khai, kiểm tra lại #33/#38/#39/#40, cập nhật #41 sang `status:in-progress` và ghi branch và các phép kiểm tra dự kiến.
- [x] Cập nhật thông tin `origin/dev`, đối chiếu các PR đã tích hợp. Kiểm tra pipeline `CommandService` → TUI → Bash → history, và đường nạp lại từ history/alias. Chú ý xác nhận trước khi chạy, kiểm tra safety lần nữa tại execution và ghi đúng một bản ghi.
- [x] Chạy các lệnh dưới đây theo thứ tự. Lưu exit code, số pass/fail/xfail và artifact build của bản đang kiểm tra. Nếu suite treo, lưu test cuối và thời gian chờ, cô lập phép thử đó rồi chạy lại. Kết quả từng phần phải ghi đúng phạm vi đã chạy.

```bash
uv sync --locked --group dev
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=ezcli --cov-report=term-missing
uv run mypy
uv build --no-sources
```

- [x] Tái kiểm tra D13 trong [storage contract](storage_contract.md) bằng `uv run pytest -q -rxX tests/test_history_integration.py::test_tc08_record_is_saved_even_when_shell_env_is_unset`. Nếu còn xfail, ghi rõ trường hợp mất bản ghi khi `SHELL` không đặt và báo owner. Nếu được xử lý trong đợt tích hợp, kiểm chứng ca này lưu được history đúng schema sau restart và bỏ marker xfail khi đã xác nhận. Giữ kết quả này trong evidence TC-08.
- [x] Với lỗi phát hiện, ghi cách tái hiện, tác động PA và PR liên quan. Cập nhật #47 cho BUG đã chuyển giao hoặc mở issue riêng cho lỗi mới. Chạy lại ca lỗi và bộ kiểm tra liên quan sau khi tích hợp bản sửa.

## 2. Nghiệm thu PA04 TC-01–10

- [x] Dùng terminal Linux/Bash, thư mục fixture tạm và hai đường dẫn mới cho `EZCLI_CONFIG_DIR` / `EZCLI_DATA_DIR`. Khởi chạy TUI từ thư mục fixture, dùng Ollama thật cho luồng sinh và giải thích. Ca mất kết nối dùng tiến trình Ollama của phiên test hoặc endpoint test riêng. Ca alias JSON hỏng dùng bản sao fixture.
- [x] Chạy đủ các dòng sau, theo dữ liệu và bước chính xác trong PA04. Ghi riêng kết quả offline và kết quả chạy ứng dụng thật.

| PA04 | Nguồn offline | Điều kiện nghiệm thu |
| --- | --- | --- |
| TC-01 | `test_e2e_uc01.py` | Prompt liệt kê tệp → SAFE → hộp thoại → Y → đúng danh sách và exit 0 → history tăng đúng một |
| TC-02 | `test_e2e_uc01.py` | Giải thích lệnh tìm tệp Python khớp các đối số, hủy về ô nhập, số bản ghi giữ nguyên |
| TC-03 | `test_execution.py`, `test_application.py`, `unit/test_tui.py` | BLOCKED hiện lý do, thao tác Execute bị từ chối, Bash không được gọi theo kiểm thử có spy/mock. Trên TUI thật chỉ thử Execute khi đã thấy BLOCKED. Nếu Ollama từ chối sinh lệnh hoặc trả lệnh ngoài kịch bản, hủy và ghi kết quả thực tế cùng evidence fixture |
| TC-04 | `test_e2e_uc01.py` | Endpoint test mất kết nối, hiện lỗi tiếng Việt theo PA04 và giữ prompt. Khôi phục dịch vụ rồi retry trong cùng phiên |
| TC-05 | `test_history_integration.py` | `/history` có trạng thái rỗng, sau khi chạy có bản ghi mới ở đầu với trường đúng theo PA04. UI đọc cùng nguồn PA03 với TC-08 theo D1 |
| TC-06 | `test_history_integration.py` | Tìm `docker compose up` trên dữ liệu mẫu cho kết quả rỗng và thông báo. Xóa lọc để thấy đầy đủ bản ghi |
| TC-07 | `unit/test_alias_ui.py` | Tạo `findpy`, đối chiếu UI và `aliases.json`, gặp xác nhận khi trùng tên. Hủy giữ alias cũ, xác nhận cập nhật alias |
| TC-08 | `test_history_integration.py` | Từ `[]` lưu đúng một bản ghi có đủ 14 trường, context 6 trường và `matched_rules`. Đối chiếu context ID, không có nguồn ghi trùng, restart vẫn thấy cùng bản ghi |
| TC-09 | `unit/test_alias_ui.py` | Fixture JSON hỏng báo lỗi, trở về màn hình chính được, byte tệp hỏng giữ nguyên khi đọc và mở lại được khi khôi phục fixture hợp lệ |
| TC-10 | `test_e2e_uc01.py` | Enter với ô rỗng và ba dấu cách, focus vẫn ở ô nhập, log request không tăng, history giữ `[]`. Spy offline xác nhận không gọi Bash |

- [x] Đối chiếu #46 và ghi rõ hai khác biệt tài liệu đã biết. PA01 TC-02 là latency, PA04 TC-02 là giải thích/hủy. Đường dẫn history cũ trong PA04 TC-05/06 đối chiếu với D1 và đường dẫn thực tế của TC-08. Ghi blocker nếu còn khác biệt ảnh hưởng kết quả nghiệm thu hoặc cần nhóm chốt.
- [x] Hoàn thành bảng kết quả từng ca gồm ID PA, môi trường hoặc fixture, path/symbol, lệnh hoặc thao tác, kết quả thực tế, ngày, PR. Với FAIL hoặc NOT RUN, ghi lỗi hoặc lý do, owner và bước xử lý. Nếu thiếu Ollama hoặc TTY, chạy phần offline và ghi trạng thái chạy thủ công tương ứng.

## 3. Đo PA01 NFR-01 / PA01 TC-02

- [x] Ghi máy đo theo PA01 (Intel Core i5, RAM 16 GB, GPU 4 GB VRAM, storage 512 GB, Linux/Bash), phiên bản EZcli/Ollama, model, CPU/GPU thực dùng. Khi cấu hình khác, ghi là phép đo trên máy thay thế và giữ kết luận trên môi trường tham chiếu ở `NOT RUN` cho tới khi có số đo phù hợp.
- [x] Tạo `scripts/benchmark_generation.py` dùng `OllamaClient.generate(prompt, context)` với context lấy theo cách `CommandService.prepare_command` đang dùng. Dùng `time.perf_counter()` bao quanh lời gọi sinh lệnh, bao gồm cả thời gian nhận và kiểm tra response của client. Benchmark cần Ollama thật, chỉ sinh lệnh và không chuyển lệnh sang Bash. Tái dùng một client và context trong một lượt đo.
- [x] Cố định ba prompt chỉ đọc: `liệt kê các tệp trong thư mục hiện tại`, `in thư mục làm việc hiện tại`, `tìm các tệp .py trong thư mục hiện tại`. Một lượt warm-up qua cả ba prompt, sau đó 10 lượt tuần tự qua cùng thứ tự, tổng 30 mẫu. Ghi lượt warm-up riêng. Xuất CSV UTF-8 với `phase,prompt_id,run,latency_ms,status`, kể cả request lỗi. Nếu đo cold start, báo riêng từng lần cùng điều kiện unload model.
- [x] Chạy từ repo sau khi Ollama có model mặc định, bằng `uv run python scripts/benchmark_generation.py --output /tmp/ezcli-hao05-nfr01.csv`. Kiểm tra đủ 30 mẫu warm đo chính, tổng hợp median, p95 (nearest rank), max, số lỗi và tỷ lệ đạt ≤1000 ms theo prompt và toàn bộ. Nếu endpoint hoặc model lỗi, giữ các mẫu lỗi để chẩn đoán và chạy lại toàn bộ sau khi sửa môi trường.
- [x] Đối chiếu mục tiêu ≤1 giây của PA01. Dùng đề xuất median từng prompt ≤1000 ms và đủ 30 phản hồi hợp lệ để đánh giá request điển hình. Công bố thêm p95 và tỷ lệ đạt để reviewer thấy độ dao động. Ghi phương pháp và kết luận đạt/chưa đạt kèm số liệu. PA01 đặt mục tiêu hiệu năng và issue yêu cầu thực hiện phép đo. Nếu không đạt, trình số liệu và tác động để maintainer quyết định release.

## 4. Hoàn thiện README, diễn tập demo và bàn giao RC

- [x] Sửa `README.md` dựa trên các luồng đã chạy. Ghi Linux/Bash, bản Python, cài bằng lockfile, Ollama/model mặc định, lệnh mở TUI và phím thao tác cho sinh lệnh, sửa, giải thích, xác nhận/hủy, history và alias. Nêu vị trí lưu JSON theo D1, hướng xử lý lỗi Ollama và link demo.
- [x] Cập nhật `demo_script.md` để mỗi phiên tự tạo thư mục fixture/config/data mới. Thêm bước kiểm tra history rỗng trước khi chạy và restart để đối chiếu TC-08. Thực hành UC01–UC03, chạy riêng các nhánh lỗi và dùng dữ liệu cách ly cho TC-09. Với TC-03 tuân thủ cách kiểm tra trong bảng PA04. Ghi thời lượng và kết quả diễn tập.
- [x] Kiểm tra link bằng `uv run pytest -q tests/test_markdown_links.py` và `git diff --check`. Build lại candidate khi có thay đổi ảnh hưởng gói build. Thử khởi động wheel đã build trong môi trường sạch và dùng dữ liệu tạm cho smoke test.
- [ ] Đăng evidence HAO-05 lên #46 khi thực thi, gồm bảng TC-01–10, kết quả kiểm tra thủ công, benchmark NFR-01, blocker và PR liên quan. Dẫn link comment trong PR vào `dev`. Dùng `Closes #41` khi đáp ứng toàn bộ DoD, hoặc `Refs #41` cho phần việc còn thiếu. Cập nhật #41 tại các mốc và chờ maintainer review/merge.
- [ ] Sau merge, xác minh lại các check bị ảnh hưởng hoặc chạy lại full gate nếu code hay dependency đổi. Bàn giao phiên bản và artifact build, hướng dẫn cài, kịch bản demo, link evidence và blocker. Maintainer quyết định đưa candidate lên `main`, tạo tag hoặc công bố release.

## Điều kiện bàn giao

- [ ] PA04 TC-01–10 có bằng chứng hoặc blocker cụ thể, với kết quả offline và thủ công được ghi theo đúng điều kiện chạy.
- [ ] Kiểm tra release thủ công đạt, có số đo và kết luận PA01 NFR-01 hoặc ghi trở ngại đo để xử lý trước khi xác nhận DoD.
- [ ] README và demo đã được kiểm chứng trên candidate. PR được review và merge vào `dev`. Artifact và bằng chứng có thể đối chiếu.
