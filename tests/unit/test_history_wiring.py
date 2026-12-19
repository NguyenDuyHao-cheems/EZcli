"""History wiring: one PA03 record per finished request, same source for /history.

Runs the real TUI headless with a fake LLM and a patched ``execute_command`` so no
shell command is ever executed.
"""

from __future__ import annotations

import asyncio
import errno
import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from textual.pilot import Pilot

from ezcli.application import CommandService
from ezcli.domain.models import ExecutionResult, ExecutionStatus, SafetyResult
from ezcli.safety import check_command
from ezcli.storage import HistoryRecorder, create_history_recorder
from ezcli.tui import EZcliApp


@dataclass(frozen=True)
class FakeLLMResult:
    success: bool
    content: str = ""
    error: str = ""


class FakeLLM:
    def generate(self, prompt: str, context: dict[str, str]) -> FakeLLMResult:
        return FakeLLMResult(True, "echo hi")

    def explain(self, command: str) -> FakeLLMResult:
        return FakeLLMResult(True, "prints hi")


def fake_execute(
    command: str, *, confirmed: bool, cwd: Path | None = None
) -> ExecutionResult:
    safety: SafetyResult = check_command(command)
    return ExecutionResult(
        status=ExecutionStatus.SUCCESS,
        safety=safety,
        stdout="hi\n",
        stderr="",
        exit_code=0,
        execution_duration_ms=4,
    )


def make_app(tmp_path: Path) -> tuple[EZcliApp, HistoryRecorder]:
    recorder = create_history_recorder(
        config_path=tmp_path / "config.json", history_path=tmp_path / "history.json"
    )
    return EZcliApp(service=CommandService(FakeLLM(), recorder)), recorder  # type: ignore[arg-type]


async def wait_for_state(app: EZcliApp, pilot: Pilot[None], state: str) -> None:
    for _ in range(60):
        await pilot.pause(0.05)
        if app.state.value == state:
            return
    raise AssertionError(f"UI never reached {state!r}, stuck in {app.state.value!r}")


async def generate(app: EZcliApp, pilot: Pilot[None]) -> None:
    await pilot.pause()
    app.query_one("#prompt").focus()
    await pilot.press(*"list files")
    await pilot.press("enter")
    await wait_for_state(app, pilot, "review")


def run(
    flow: Callable[[EZcliApp, Pilot[None]], Awaitable[None]], app: EZcliApp
) -> None:
    async def main() -> None:
        async with app.run_test() as pilot:
            await flow(app, pilot)

    asyncio.run(main())


def history(tmp_path: Path) -> list[dict[str, object]]:
    path = tmp_path / "history.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


@pytest.fixture(autouse=True)
def patched(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("ezcli.tui.execute_command", fake_execute)
    monkeypatch.chdir(tmp_path)  # a stray legacy file would land here


async def execute_flow(app: EZcliApp, pilot: Pilot[None]) -> None:
    await generate(app, pilot)
    await pilot.press("e")
    await pilot.pause(0.1)
    await pilot.press("y")
    await app.workers.wait_for_complete()
    await wait_for_state(app, pilot, "idle")


def test_executed_command_is_recorded_exactly_once_in_the_pa03_file(
    tmp_path: Path,
) -> None:
    app, _ = make_app(tmp_path)
    run(execute_flow, app)
    entries = history(tmp_path)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["status"] == "success"
    assert entry["safety_level"] == "safe"
    assert entry["exit_code"] == 0
    assert entry["stdout"] == "hi\n"
    assert entry["execution_duration_ms"] == 4
    context = entry["context"]
    assert isinstance(context, dict)
    assert context["context_id"] == entry["context_id"]
    assert not (tmp_path / ".ezcli_history.json").exists()  # legacy store is gone


def test_explanation_is_kept_in_the_record(tmp_path: Path) -> None:
    async def flow(app: EZcliApp, pilot: Pilot[None]) -> None:
        await generate(app, pilot)
        await pilot.press("d")
        await wait_for_state(app, pilot, "review")
        await pilot.press("e")
        await pilot.pause(0.1)
        await pilot.press("y")
        await app.workers.wait_for_complete()
        await wait_for_state(app, pilot, "idle")

    app, _ = make_app(tmp_path)
    run(flow, app)
    assert history(tmp_path)[0]["explanation"] == "prints hi"


def test_cancelling_the_confirmation_writes_no_history(tmp_path: Path) -> None:
    async def flow(app: EZcliApp, pilot: Pilot[None]) -> None:
        await generate(app, pilot)
        await pilot.press("e")
        await pilot.pause(0.1)
        await pilot.press("n")
        await wait_for_state(app, pilot, "review")

    app, _ = make_app(tmp_path)
    run(flow, app)
    assert history(tmp_path) == []


def test_history_command_reads_the_same_store(tmp_path: Path) -> None:
    async def flow(app: EZcliApp, pilot: Pilot[None]) -> None:
        await execute_flow(app, pilot)
        app.query_one("#prompt").focus()
        await pilot.press(*"/history")
        await pilot.press("enter")
        await pilot.pause(0.3)
        shown = str(app.query_one("#result").render())
        assert "LỊCH SỬ" in shown
        assert "echo hi" in shown

    app, _ = make_app(tmp_path)
    run(flow, app)


def test_storage_failure_warns_without_hiding_output_and_unlocks_the_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_replace = os.replace

    def failing_replace(src: object, dst: object) -> None:
        if str(dst).endswith("history.json"):
            raise OSError(errno.ENOSPC, "No space left on device")
        real_replace(src, dst)  # type: ignore[arg-type]

    shown: list[str] = []

    async def flow(app: EZcliApp, pilot: Pilot[None]) -> None:
        monkeypatch.setattr(os, "replace", failing_replace)
        await execute_flow(app, pilot)
        shown.append(str(app.query_one("#result").render()))

    app, _ = make_app(tmp_path)
    run(flow, app)
    assert "hi" in shown[0]  # command output is still displayed
    assert "Cảnh báo" in shown[0]
    assert history(tmp_path) == []


def test_record_outcome_writes_once_per_request_and_needs_a_context(
    tmp_path: Path,
) -> None:
    recorder = create_history_recorder(
        config_path=tmp_path / "config.json", history_path=tmp_path / "history.json"
    )
    service = CommandService(FakeLLM(), recorder)  # type: ignore[arg-type]
    prepared = service.prepare_command("list files")
    result = fake_execute(prepared.generated.command, confirmed=True)

    assert service.record_outcome(prepared, result) is not None
    assert service.record_outcome(prepared, result) is None  # same request again
    assert len(history(tmp_path)) == 1

    no_context = type(prepared)(prepared.generated, prepared.safety, None)
    with pytest.raises(ValueError, match="environment context"):
        service.record_outcome(no_context, result)
