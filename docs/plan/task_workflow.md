# EZcli — GitHub task workflow

Live source: [all plan tasks](https://github.com/NguyenDuyHao-cheems/EZcli/issues?q=is%3Aissue+label%3Aezcli-task). Plan: [implement_plan.md](implement_plan.md). Evidence is tracked in the [PA matrix issue](https://github.com/NguyenDuyHao-cheems/EZcli/issues/46) and [bug register issue](https://github.com/NguyenDuyHao-cheems/EZcli/issues/47). Development target: `dev`; release target: `main`. Original 19 tasks were migrated on 19/12/2026; the IDs, deadlines, ownership and dependencies are preserved. A merged design/implementation deliverable is Done for tracking, not proof of all PA acceptance tests or group decisions. Check open contract decisions in the associated PRs before integration.

## Lifecycle and operating rules

| Label | Meaning |
|---|---|
| `status:todo` | Ready to take, no start evidence yet |
| `status:in-progress` | Member or agent has actually started |
| `status:blocked` | Pending dependency, decision or blocker; comment required |
| `status:in-review` | Ready PR opened, pending review/merge |
| `status:done` | Closed as completed after verified integration |

One label only. Issue state is authoritative for closure. `blocked:dependency` identifies blocked issues waiting only for task dependencies. Manual blockers must not have that label. Dependencies use the exact section `## Dependencies` with lines `- #23 (HAO-01)`; check all before starting. A task closed as not planned is not a completed dependency. Keep manual blockers until resolved. Do not silently change scope or deadline.

## Agent and member workflow

1. Authenticate once with `gh auth login` (or use authorized GitHub MCP). Use `python scripts/taskboard.py list` to see real-time status from GitHub without pulling code. `gh issue view 30 --comments` provides scope, dependency and evidence.
2. When assigned/authorized, check dependencies, then `python scripts/taskboard.py status 30 in-progress`. Comment with branch, scope and intended checks: `gh issue comment 30 --body 'Started: feat/ha-03-history-store; next: schema and migration tests.'`
3. After a meaningful milestone: `gh issue comment 30 --body 'Done: schema validation. Next: migration/FIFO. Tests: NOT RUN.'` Tick acceptance criteria only as supported. Use `python scripts/taskboard.py status 30 blocked` and a comment when blocked. For dependency-only blockers use `python scripts/taskboard.py refresh` to reconcile; manual blockers are preserved.
4. Open a PR against dev: `gh pr create --base dev --draft`. Include `Closes #30` in the body only when the PR resolves the entire Issue (partial work uses `Refs #30`). Set in-review when ready; complete the evidence steps below and verify owner review before merge. `python scripts/taskboard.py status 30 in-review` is available regardless of Actions.
5. GitHub closes linked Issues when a completing PR merges into default dev. Verify closure, use `python scripts/taskboard.py refresh` to reconcile done labels and dependency readiness. Do not mark an unmerged task Done or close it manually simply because code exists. The workflow automates labels and dependency refresh if enabled; it is not CI, and all test/lint/type checks remain manual.

## PA và bug evidence

- Khi PR thay đổi implementation, test hoặc tài liệu PA, ghi comment vào [PA matrix issue](https://github.com/NguyenDuyHao-cheems/EZcli/issues/46) cho các mã PA/TC bị ảnh hưởng. Ghi task, trạng thái, path/symbol, lệnh hoặc test ID, kết quả thực tế, commit hoặc PR đã kiểm và ngày. Ghi `NOT RUN` nếu chưa chạy. Nếu không ảnh hưởng PA, giải thích trong mô tả PR.
- Khi xử lý BUG đã chuyển giao, ghi mã BUG, trạng thái và bằng chứng vào comment trên [bug register issue](https://github.com/NguyenDuyHao-cheems/EZcli/issues/47). Với lỗi mới, mở issue riêng và ghi cách tái hiện, kết quả mong đợi và bằng chứng xác minh.
- Dẫn link trực tiếp đến comment bằng chứng trong PR. Reviewer đối chiếu trước khi merge. Nếu kết quả thay đổi sau review hoặc sau merge, thêm comment cập nhật. Khi release, đối chiếu TC01–10 và các blocker theo từng mã PA/TC.

## GitHub Projects setup (repository owner, once)

The repository Issues connection cannot administer account-owned Projects. Run from a checkout after merging this setup PR:

```bash
gh auth status
gh auth refresh -s project
python scripts/taskboard.py setup-project
````

The script reuses an open Project with title `EZcli — Implementation` (or creates it), links it to the repository, adds all Issues labelled `ezcli-task` including closed tasks, and populates custom `Task status` and `Deadline` fields. No token is stored. It requires project write access; if the project does not exist, creating it requires the repository owner's account. If multiple projects share the title, use `--project NUMBER` explicitly. The Project is not made public or shared automatically; grant team project access to appropriate members yourself.

Open the printed Project URL; create a Board view grouped by **Task status** (not the default Status field), and a Table view including assignees and Deadline. Issue labels (canonical) are synchronized to this mirror with `python scripts/taskboard.py sync-project --project NUMBER`; run after status changes or merge. Project Status itself does not update from custom labels automatically. For immediate live data without Project refresh, use GitHub Issues filters or taskboard list.

## Live issue views

- [My work](https://github.com/NguyenDuyHao-cheems/EZcli/issues?q=is%3Aissue+is%3Aopen+assignee%3A%40me+label%3Aezcli-task)
- [Todo](https://github.com/NguyenDuyHao-cheems/EZcli/issues?q=is%3Aissue+is%3Aopen+label%3Astatus%3Atodo)
- [In progress](https://github.com/NguyenDuyHao-cheems/EZcli/issues?q=is%3Aissue+is%3Aopen+label%3Astatus%3Ain-progress)
- [Review](https://github.com/NguyenDuyHao-cheems/EZcli/issues?q=is%3Aissue+is%3Aopen+label%3Astatus%3Ain-review)
- [Blocked](https://github.com/NguyenDuyHao-cheems/EZcli/issues?q=is%3Aissue+is%3Aopen+label%3Astatus%3Ablocked)
- [Done](https://github.com/NguyenDuyHao-cheems/EZcli/issues?q=is%3Aissue+is%3Aclosed+label%3Aezcli-task)

Automation must not imply tests ran. If automation or GitHub authentication fails, keep the Issue open, document the actual status, and use the CLI/MCP manual path. Never execute generated Bash from fixtures as part of checking safety.
