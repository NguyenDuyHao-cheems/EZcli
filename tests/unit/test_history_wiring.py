"""History wiring: one PA03 record per finished request, same source for /history.

Runs the real TUI headless with a fake LLM and a patched ``execute_command`` so no
unsafe shell command is ever executed. Includes an isolated BUG-01 regression test
using a harmless command.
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
from ezcli.tui import EZcliApp, HistoryScreen


@dataclass(frozen=True)
class FakeLLMResult:
    success: bool
    content: str = ""
    error: str = ""


class FakeLLM:
    def __init__(
        self, command: str = "echo hi", explanation: str = "prints hi"
    ) -> None:
        self._command = command
        self._explanation = explanation
        self.generate_calls = 0
        self.explain_calls = 0

    def generate(self, prompt: str, context: dict[str, str]) -> FakeLLMResult:
        self.generate_calls += 1
        return FakeLLMResult(True, self._command)

    def explain(self, command: str) -> FakeLLMResult:
        self.explain_calls += 1
        return FakeLLMResult(True, self._explanation)


def fake_execute(
    command: str,
    *,
    confirmed: bool,
    confirmed_safety: SafetyResult | None = None,
    cwd: Path | None = None,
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


def make_app(tmp_path: Path, llm: FakeLLM | None = None) -> tuple[EZcliApp, FakeLLM]:
    fake_llm = llm or FakeLLM()
    recorder = create_history_recorder(
        config_path=tmp_path / "config.json", history_path=tmp_path / "history.json"
    )
    return EZcliApp(service=CommandService(fake_llm, recorder)), fake_llm  # type: ignore[arg-type]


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


def history(history_path: Path) -> list[dict[str, object]]:
    if not history_path.exists():
        return []
    data = json.loads(history_path.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


@pytest.fixture(autouse=True)
def patched(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("ezcli.application.execute_command", fake_execute)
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
    entries = history(tmp_path / "history.json")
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
        assert "prints hi" in str(app.query_one("#result").render())
        await pilot.press("e")
        await pilot.pause(0.1)
        await pilot.press("y")
        await app.workers.wait_for_complete()
        await wait_for_state(app, pilot, "idle")

    app, fake_llm = make_app(tmp_path)
    run(flow, app)
    assert fake_llm.generate_calls == 1
    assert fake_llm.explain_calls == 1
    entries = history(tmp_path / "history.json")
    assert len(entries) == 1
    assert entries[0]["explanation"] == "prints hi"


def test_describe_then_abort_writes_no_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def spy_execute(
        command: str,
        *,
        confirmed: bool,
        confirmed_safety: SafetyResult | None = None,
        cwd: Path | None = None,
    ) -> ExecutionResult:
        nonlocal calls
        calls += 1
        return fake_execute(
            command, confirmed=confirmed, confirmed_safety=confirmed_safety, cwd=cwd
        )

    monkeypatch.setattr("ezcli.application.execute_command", spy_execute)

    async def flow(app: EZcliApp, pilot: Pilot[None]) -> None:
        await generate(app, pilot)
        await pilot.press("d")
        await wait_for_state(app, pilot, "review")
        assert "prints hi" in str(app.query_one("#result").render())
        await pilot.press("a")
        await wait_for_state(app, pilot, "idle")

    app, fake_llm = make_app(tmp_path)
    run(flow, app)
    assert fake_llm.generate_calls == 1
    assert fake_llm.explain_calls == 1
    assert calls == 0
    assert history(tmp_path / "history.json") == []


def test_cancelling_the_confirmation_writes_no_history(tmp_path: Path) -> None:
    async def flow(app: EZcliApp, pilot: Pilot[None]) -> None:
        await generate(app, pilot)
        await pilot.press("e")
        await pilot.pause(0.1)
        await pilot.press("n")
        await wait_for_state(app, pilot, "review")

    app, _ = make_app(tmp_path)
    run(flow, app)
    assert history(tmp_path / "history.json") == []


def test_history_command_reads_the_same_store(tmp_path: Path) -> None:
    async def flow(app: EZcliApp, pilot: Pilot[None]) -> None:
        await execute_flow(app, pilot)
        app.query_one("#prompt").focus()
        await pilot.press(*"/history")
        await pilot.press("enter")
        await pilot.pause(0.3)
        assert isinstance(app.screen, HistoryScreen)
        header = str(app.screen.query_one("#history-header").render())
        detail = str(app.screen.query_one("#history-detail").render())
        assert "LỊCH SỬ" in header
        assert "echo hi" in detail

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
    assert history(tmp_path / "history.json") == []


def test_record_outcome_writes_once_per_request_and_needs_a_context(
    tmp_path: Path,
) -> None:
    recorder: HistoryRecorder = create_history_recorder(
        config_path=tmp_path / "config.json", history_path=tmp_path / "history.json"
    )
    service = CommandService(FakeLLM(), recorder)  # type: ignore[arg-type]
    prepared = service.prepare_command("list files")
    result = fake_execute(prepared.generated.command, confirmed=True)

    assert service.record_outcome(prepared, result) is not None
    assert service.record_outcome(prepared, result) is None  # same request again
    assert len(history(tmp_path / "history.json")) == 1

    no_context = type(prepared)(prepared.generated, prepared.safety, None)
    with pytest.raises(ValueError, match="environment context"):
        service.record_outcome(no_context, result)


def test_bug01_single_pa03_history_survives_restart_without_legacy_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HAO-04.5 / BUG-01: default stores persist once in data dir across restarts."""
    from ezcli.execution import execute_command as real_execute_command

    config_dir = tmp_path / "config"
    data_dir = tmp_path / "data"
    work_dir = tmp_path / "workspace"
    work_dir.mkdir()

    monkeypatch.setenv("EZCLI_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("EZCLI_DATA_DIR", str(data_dir))
    monkeypatch.chdir(work_dir)
    monkeypatch.setattr("ezcli.application.execute_command", real_execute_command)

    first_app = EZcliApp(service=CommandService(llm_client=FakeLLM("echo bug01-ok")))  # type: ignore[arg-type]
    run(execute_flow, first_app)

    history_path = data_dir / "history.json"
    entries = history(history_path)
    assert len(entries) == 1
    entry = entries[0]
    assert entry["prompt"] == "list files"
    assert entry["command"] == "echo bug01-ok"
    assert entry["safety_level"] == "safe"
    assert entry["status"] == "success"
    assert entry["exit_code"] == 0
    assert entry["stdout"] == "bug01-ok\n"
    assert entry["stderr"] == ""
    assert isinstance(entry["execution_duration_ms"], int)
    assert entry["matched_rules"] == []
    assert isinstance(entry["context"], dict)
    assert entry["context"]["context_id"] == entry["context_id"]
    assert entry["context"]["working_directory"] == str(work_dir)
    assert not (work_dir / ".ezcli_history.json").exists()

    # Restart with a fresh app and default service pointing at the same data dir.
    restarted_app = EZcliApp(
        service=CommandService(llm_client=FakeLLM("echo unused"))  # type: ignore[arg-type]
    )

    async def read_history_after_restart(app: EZcliApp, pilot: Pilot[None]) -> None:
        await pilot.pause()
        app.query_one("#prompt").focus()
        await pilot.press(*"/history")
        await pilot.press("enter")
        await pilot.pause(0.3)
        assert isinstance(app.screen, HistoryScreen)
        header = str(app.screen.query_one("#history-header").render())
        detail = str(app.screen.query_one("#history-detail").render())
        assert "LỊCH SỬ" in header
        assert "echo bug01-ok" in detail
        assert "list files" in detail
        assert "Mã thoát: 0" in detail

    run(read_history_after_restart, restarted_app)
    assert not (work_dir / ".ezcli_history.json").exists()
    assert len(history(history_path)) == 1
