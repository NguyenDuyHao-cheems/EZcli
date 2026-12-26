# EZcli

EZcli turns natural-language requests into Bash commands using a local Ollama
model. The terminal interface shows the proposed command and its safety level,
lets you inspect or edit it, and asks for confirmation before execution.

## Requirements

- Linux and Bash
- Python 3.12 or later and uv
- Ollama with the local model `qwen2.5-coder:3b`

## Installation

```bash
git clone https://github.com/NguyenDuyHao-cheems/EZcli.git
cd EZcli
uv sync --locked
```

If Ollama is not already running, start it in another terminal with
`ollama serve`. Install the model and launch the app from the directory where
you want Bash commands to run:

```bash
ollama pull qwen2.5-coder:3b
uv run ezcli
```

When launching outside the checkout, use
`uv run --project /path/to/EZcli ezcli`.

## Keyboard controls

| Action | Keys |
| --- | --- |
| Generate a command | Type a request and press `Enter` |
| Explain or modify the proposed command | `D` or `M` from the review screen |
| Request execution | `E`, then `Y` to confirm or `N` to return to review |
| Cancel a proposed command | `A` or `Esc` |
| Open history and search past commands | `F2` or `/history` |
| Manage aliases | `F3` or `/alias` |
| Quit | `Ctrl+Q` |

In history or aliases, select an entry and press `Enter` to load its command
into review. Review commands carefully before approving them. Commands
classified as `BLOCKED` cannot be executed through EZcli.

If Ollama is unavailable, check that the local service is running at
`http://localhost:11434` and that the model appears in `ollama list`. Retry
the same request in EZcli after the service is available.

## Local data

- History is stored in `${XDG_DATA_HOME:-~/.local/share}/ezcli/history.json`.
- Aliases are stored in `${XDG_CONFIG_HOME:-~/.config}/ezcli/aliases.json`.
- Set `EZCLI_DATA_DIR` and `EZCLI_CONFIG_DIR` to use separate directories for
  a demo or test session.

Ollama requests are logged locally in `logs/llm-debug.json` under the working
directory. The debug log can include prompts, local paths, model output and
errors. Review its contents before sharing it.

## Development

```bash
uv sync --locked --group dev
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=ezcli --cov-report=term-missing
uv run mypy
uv build --no-sources
```

See the [keyboard demo](docs/plan/demo_script.md) and
[implementation plan](docs/plan/implement_plan.md).

## License

See [LICENSE](LICENSE).
