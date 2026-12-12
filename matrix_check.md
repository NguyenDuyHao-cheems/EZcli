# PA compliance matrix — EZcli

Baseline 12/12/2026, branch dev. Đây là baseline audit tĩnh, không phải kết quả nghiệm thu. PA01–04 bản nhóm cung cấp là nguồn yêu cầu; HAO-01 đồng bộ bản chính thức và xác minh ID/chi tiết từng dòng. Không tự sửa đặc tả để khớp code.

## Quy ước

- Missing: chưa thấy implementation; Partial: có một phần hoặc chưa đủ bằng chứng; Unverified: chưa xác minh; Implemented: code đầy đủ nhưng chưa nghiệm thu; Verified: test thực tế đạt và có bằng chứng; Blocked: có trở ngại ghi rõ.
- Evidence phải có path/symbol, test command hoặc test ID, kết quả thực tế, commit/PR và ngày kiểm tra. Không ghi PASS nếu chưa chạy. Tách test fail khỏi trạng thái implementation.
- Mỗi dòng có owner suy ra từ task ID trong [implement_plan.md](implement_plan.md). Cập nhật khi thay đổi code/test/PA, cùng PR. Khi regression, hạ trạng thái và ghi blocker.

## Matrix

| PA / ID | Tiêu chí | Status | Evidence hiện tại | Task | Verification | Kết quả / blocker | Updated |
|---|---|---|---|---|---|---|---|
| PA01 FR01–03 | Nhập prompt, sinh và hiển thị Bash | Partial | tui/, llm/ | DUONG-02 | TC01 | NOT RUN | 12/12/2026 |
| PA01 FR04 / NFR03–04; PA02 BR01–02 | Safety và xác nhận | Partial | safety/, execution/ | HANH-02, HAO-04, DUONG-02 | TC01/03 | NOT RUN | 12/12/2026 |
| PA01 FR05–06 | Thực thi và giải thích | Partial | execution/, application/, tui/ | HAO-04, DUONG-02 | TC01/02 | NOT RUN | 12/12/2026 |
| PA01 FR07; PA02 UC02/BR04 | History, FIFO 1000 | Partial | history/, tui/; hai file | HA-03, HA-04 | TC05/08 | NOT RUN | 12/12/2026 |
| PA01 FR08; PA02 UC03/BR05 | Alias CRUD, validation | Missing | Chưa thấy alias module | HANH-03, HANH-04, DUONG-04 | TC07/09 | NOT RUN | 12/12/2026 |
| PA01 FR09 | Context | Partial | context/; 3 trường | HAO-03 | TC08 | NOT RUN | 12/12/2026 |
| PA01 FR10 | Fuzzy history | Missing | history/ | HA-04, DUONG-03 | TC06 | NOT RUN | 12/12/2026 |
| PA01 FR11 | Knowledge lookup | Unverified | plugins/ chỉ quản lý cài đặt | HAO-05 (stretch) |  | NOT RUN | 12/12/2026 |
| PA01 NFR01 | Latency mục tiêu ≤1s | Unverified | Chưa benchmark | HAO-05 | Benchmark | NOT RUN | 12/12/2026 |
| PA01 NFR02; PA02 BR03 | Local processing/data | Partial | llm/ local mặc định | HAO-04 | Local integration | NOT RUN | 12/12/2026 |
| PA01 NFR05 | Linux/Bash | Partial | execution/ | HAO-03 | Linux smoke | NOT RUN | 12/12/2026 |
| PA01 NFR06–07 | JSON, xử lý lỗi | Partial | history/; lỗi bị nuốt | HA-02, HAO-04 | TC04/08/09 | NOT RUN | 12/12/2026 |
| PA01 NFR08 | Maintainability | Partial | tests/, CI | HAO-02, HAO-05 | CI | NOT RUN | 12/12/2026 |
| PA02 UC01 | Sinh, xác nhận, thực thi | Partial | application/, tui/ | HAO-04, DUONG-02 | TC01–04/10 | NOT RUN | 12/12/2026 |
| PA03 AppConfig | config.json | Missing | Chưa thấy store | HA-02 | Config tests | NOT RUN | 12/12/2026 |
| PA03 EnvironmentContext | Context schema | Partial | context/ | HAO-03 | TC08 | NOT RUN | 12/12/2026 |
| PA03 HistoryEntry | History schema, stdout/stderr/duration | Partial | domain/models.py; 6 trường | HA-03, HAO-04 | TC08 | NOT RUN | 12/12/2026 |
| PA03 SafetyRule/HistoryRuleMatch | Rules JSON, matched_rules | Missing | safety/ hardcode | HANH-02 | TC03/08 | NOT RUN | 12/12/2026 |
| PA03 CommandAlias | aliases.json | Missing | Chưa thấy store | HANH-03 | TC07/09 | NOT RUN | 12/12/2026 |
| PA03 Plugin | Plugin catalog persistence | Partial | plugins/ hardcode | HAO-05 (stretch) | Plugin tests | NOT RUN | 12/12/2026 |
| PA04 TC-01 | Safe execution | Partial | Audit tĩnh; chưa chạy | DUONG-05 | TC-01 | NOT RUN | 12/12/2026 |
| PA04 TC-02 | Explain/cancel | Partial | Audit tĩnh; chưa chạy | DUONG-05 | TC-02 | NOT RUN | 12/12/2026 |
| PA04 TC-03 | Blocked command | Partial | Audit tĩnh; chưa chạy | HANH-05 | TC-03 | NOT RUN | 12/12/2026 |
| PA04 TC-04 | Ollama error/retry | Partial | Audit tĩnh; chưa chạy | DUONG-05 | TC-04 | NOT RUN | 12/12/2026 |
| PA04 TC-05 | History list | Partial | Audit tĩnh; chưa chạy | HA-05 | TC-05 | NOT RUN | 12/12/2026 |
| PA04 TC-06 | Fuzzy search | Missing | Audit tĩnh; chưa chạy | HA-05 | TC-06 | NOT RUN | 12/12/2026 |
| PA04 TC-07 | Alias overwrite | Missing | Audit tĩnh; chưa chạy | HANH-05 | TC-07 | NOT RUN | 12/12/2026 |
| PA04 TC-08 | JSON schema | Partial | Audit tĩnh; chưa chạy | HA-05 | TC-08 | NOT RUN | 12/12/2026 |
| PA04 TC-09 | Malformed aliases JSON | Missing | Audit tĩnh; chưa chạy | HANH-05 | TC-09 | NOT RUN | 12/12/2026 |
| PA04 TC-10 | Whitespace input | Partial | Audit tĩnh; chưa chạy | DUONG-05 | TC-10 | NOT RUN | 12/12/2026 |

## Mâu thuẫn cần chốt

- PA04 TC05/06 dùng `.ezcli_history.json` trong cwd, TC08 dùng `~/.local/share/ezcli/history.json`. Đề xuất một nguồn duy nhất theo TC08; nhóm xác nhận và cập nhật PA liên quan trước nghiệm thu.
- TC01 cần fixture history ban đầu hoặc kiểm tra tăng đúng một bản ghi.
- TC03 dùng mock LLM và executor spy để kiểm tra blocked mà không thực thi lệnh nguy hiểm.
- TUI hiện có Modify và modal nút bấm, khác mô tả ba lựa chọn / Y-n trong PA04; thống nhất tiêu chí nghiệm thu.

## Release gate

TC01–10 phải có kết quả thực tế và bằng chứng; các yêu cầu chưa đạt phải ghi blocker, owner và quyết định phạm vi. Không tính tỷ lệ Verified là code coverage. Báo cáo riêng Must/Should/Could sau khi xác nhận priority từ PA01.
