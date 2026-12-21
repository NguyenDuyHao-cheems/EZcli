# AGENTS.md

Compact guide for AI agents working in this repository. Verify against current
config before relying on anything here.

## Stack

- Python 3.12+, managed by **uv**. Build backend: `uv_build`.
- TUI: **Textual**; CLI: **Typer** (`ezcli = "ezcli.cli:app"`).
- Local LLM via **Ollama** (default `qwen2.5-coder:3b` at `http://localhost:11434`).
- Tests: **pytest**; lint/format: **Ruff**; types: **mypy strict**;

## Commands

Install (use the lockfile locally):

```bash
uv sync --locked --group dev
```

If you change dependencies, regenerate the lockfile with `uv lock` (or `uv add`),
or `uv sync --locked` will fail.

Run the app (launches the Textual TUI):

```bash
uv run ezcli
```

Full verification — run manually in this order (no code CI per implementation plan):

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=ezcli --cov-report=term-missing
uv run mypy
uv build --no-sources
```

Focused checks:

```bash
uv run pytest tests/test_safety.py::test_safe_command   # single test
uv run pytest tests/unit/                              # offline/mock unit tests
uv run ruff format .                                   # auto-format
uv run pre-commit run --all-files                      # all hooks, manual
```

## Architecture

Single package under `src/ezcli/`. Entry point `cli.py` → `tui.run()`.

- `application/CommandService` orchestrates generate → safety → history.
- `llm/`: `LLMClient` is a **Protocol** (client.py); `OllamaClient` and
  `MockLLMProvider` implement it. Swap `MockLLMProvider` for tests/offline.
- `context/` collects `{current_directory, shell, operating_system}` and injects
  it into the prompt.
- `safety/` is pure-regex classification (SAFE/WARNING/BLOCKED).
- `execution/` runs everything through `bash -c`; target platform is **Linux + Bash only**.
- `domain/models.py` holds the shared dataclasses/enums (`SafetyLevel`, `ExecutionStatus`, `HistoryEntry`).

Safety is checked twice: once at generation (application) and again at execution
(execution). `WARNING` only changes the label, not the confirmation flow.

## Gotchas

- **All tests run offline** — no real Ollama required. Unit tests patch
  `ezcli.llm.urlopen`.
- Pre-commit hooks auto-fix and **abort the commit** when they rewrite files.
  Re-stage (`git add -u`) and commit again. Install once with
  `uv run pre-commit install`.
- `mypy` is `strict = true` over `src` and `tests`.
- Coverage has `fail_under = 0`; a low coverage number does not fail the check.
- Build artifacts `dist/` and `site/` are gitignored.

## Conventions

- Branch names and commit subjects: `<type>/<short-description>` and
  `<type>: <short description>`. Types: `docs`, `chore`, `feat`, `test`, `fix`, `ci`, `refactor`.
- PR target: **`dev`** (default integration branch); `main` is for release.

## TUI

- Prefer `no mouse` design. Prior using only keyboard when working with TUI

## PA traceability (mandatory)

- Before coding, read the [implementation plan](docs/plan/implement_plan.md), the relevant PA requirements and the [PA matrix issue](https://github.com/NguyenDuyHao-cheems/EZcli/issues/46). Identify task and PA IDs.
- For each PR changing implementation, tests or PA documents, post evidence for affected PA IDs as a comment on the PA matrix issue and link that comment in the PR description. If no PA IDs are affected, explain why in the PR description.
- Record status, code path/symbol, verification command or test ID, actual result, commit/PR reference and date. Never mark Verified/PASS without executed evidence. Use NOT RUN when unavailable.
- Record newly identified requirements and PA conflicts on the PA matrix issue. Flag conflicts as blockers.
- Downgrade status on regressions. Reviewers must verify the linked evidence against the PR before merge. At release, review TC01–10 and unresolved blockers.
- Follow the task dependencies and DoD in `implement_plan.md`; do not bypass safety checks to satisfy a test.

## Docs
- go to /docs/ to read before coding.
- Track bugs in [GitHub Issues](https://github.com/NguyenDuyHao-cheems/EZcli/issues/47). Record the BUG ID, status and verification evidence in a comment for a migrated bug. Open an issue for each new bug.
- Use `docs/plan/` for phases, tasks and design contracts.
- PA/ for the knowledge, requirement, design, and testing for this project

## GitHub task management (mandatory for agents and members)

- Live task owner, status, dependencies and progress belong in [GitHub Issues](https://github.com/NguyenDuyHao-cheems/EZcli/issues?q=is%3Aissue+label%3Aezcli-task).
- Read the linked Issue and dependency Issues before editing. Do not claim a task, bypass a dependency or close somebody else's work without authorization. If access is missing, report it.
- Once authorized to work on a task, set `status:in-progress`, then post a short start comment with the branch and intended tests. Use `python scripts/taskboard.py status <issue> in-progress` or equivalent GitHub MCP / CLI. Update the Issue after meaningful milestones (done, next, blockers, test evidence); do not publish secrets or raw local prompts/logs.
- Use exactly one `status:*` label. `status:blocked` requires a comment describing why, the dependency or decision needed, and the next action. No claims of progress based on merely opening a file.
- Open a focused PR against `dev`; use `Closes #<issue>` only when the task is actually fulfilled. Draft = in-progress; ready for review = in-review. Partial PRs use `Refs #<issue>`, not Closes. Record test results and link PA or bug evidence in the PR.
- Done means integrated deliverable with evidence; leave acceptance tests NOT RUN when not performed. Review and merge are human decisions; don't close before integration. A merged PR with a closing keyword closes the Issue; if unavailable, authorized maintainer verifies and closes as completed.
- Read [task workflow](docs/plan/task_workflow.md) for commands, dashboard and dependency refresh. Labels are the live source; Project fields are optional synchronized views.
