"""Application service coordinating EZcli command generation and execution."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from ezcli.context import get_environment_context
from ezcli.domain.models import (
    EnvironmentContext,
    ExecutionResult,
    ExecutionStatus,
    GeneratedCommand,
    SafetyLevel,
    SafetyResult,
)
from ezcli.execution import execute_command
from ezcli.llm import LLMClient, OllamaClient
from ezcli.safety import AliasStore, SafetyRuleStore, check_command
from ezcli.storage import (
    HistoryEntryView,
    HistoryRecord,
    HistoryRecorder,
    HistoryStore,
    JsonStore,
    create_history_recorder,
)


@dataclass(frozen=True)
class PreparedCommand:
    """A generated command together with its safety assessment."""

    generated: GeneratedCommand
    safety: SafetyResult
    context: EnvironmentContext | None = None


@dataclass(frozen=True)
class ExecutionOutcome:
    """Outcome of a confirmed execution attempt and any non-fatal storage error."""

    result: ExecutionResult
    history_error: str | None = None


def _create_default_history_recorder() -> HistoryRecorder:
    """Wire default PA03 stores with rule-ID FK validation and alias eviction."""
    shared_store = JsonStore()
    rule_store = SafetyRuleStore(json_store=shared_store)
    alias_store = AliasStore(json_store=shared_store)

    def _clear_evicted(history_ids: Sequence[str]) -> None:
        if not alias_store.path.exists():
            return
        for history_id in history_ids:
            alias_store.clear_source_history(history_id)

    return create_history_recorder(
        shared_store,
        rule_ids=lambda: {rule.rule_id for rule in rule_store.load()},
        on_evicted=_clear_evicted,
    )


class CommandService:
    """Coordinate command generation, safety checking, execution, and history."""

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        history_recorder: HistoryRecorder | None = None,
    ) -> None:
        self._llm_client = llm_client or OllamaClient()
        self._history_recorder = (
            history_recorder
            if history_recorder is not None
            else _create_default_history_recorder()
        )
        self.history_view = HistoryEntryView(self._history_recorder.history)

    @property
    def history_store(self) -> HistoryStore:
        """Underlying PA03 history store shared with read-only HistoryService."""
        return self._history_recorder.history

    def prepare_command(self, prompt: str) -> PreparedCommand:
        """Generate a command and assess its safety without executing it."""
        context = get_environment_context()

        result = self._llm_client.generate(prompt, context.prompt_context())
        if not result.success:
            raise RuntimeError(result.error)

        generated = GeneratedCommand(prompt=prompt, command=result.content)

        safety = check_command(generated.command)

        return PreparedCommand(
            generated=generated,
            safety=safety,
            context=context,
        )

    def prepare_existing_command(
        self,
        command: str,
        *,
        prompt: str,
    ) -> PreparedCommand:
        """Prepare a literal command (history/alias/plugin) without calling the LLM."""
        context = get_environment_context()
        safety = check_command(command)
        return PreparedCommand(
            generated=GeneratedCommand(prompt=prompt, command=command),
            safety=safety,
            context=context,
        )

    def update_prepared_command(
        self,
        prepared: PreparedCommand,
        command: str,
    ) -> PreparedCommand:
        """Update an edited command, keeping context and clearing stale explanations."""
        cleaned = command.strip()
        if not cleaned:
            raise ValueError("Command must not be blank.")
        if "\n" in cleaned or "\r" in cleaned:
            raise ValueError("Only single-line Bash commands are supported.")

        safety = check_command(cleaned)
        explanation = (
            prepared.generated.explanation
            if cleaned == prepared.generated.command
            else ""
        )
        return replace(
            prepared,
            generated=replace(
                prepared.generated,
                command=cleaned,
                explanation=explanation,
            ),
            safety=safety,
        )

    def explain_command(self, command: str) -> str:
        """Generate an explanation only when explicitly requested."""
        result = self._llm_client.explain(command)
        if not result.success:
            raise RuntimeError(result.error)
        explanation = result.content.strip()
        if not explanation:
            raise RuntimeError("Ollama returned an empty explanation.")
        return explanation

    def execute_prepared(
        self,
        prepared: PreparedCommand,
        *,
        confirmed: bool,
    ) -> ExecutionOutcome:
        """Execute one reviewed command and persist its terminal outcome once."""
        if prepared.context is None:
            raise ValueError("prepared command has no environment context snapshot")

        if not confirmed:
            return ExecutionOutcome(
                result=ExecutionResult(
                    status=ExecutionStatus.CANCELLED,
                    safety=prepared.safety,
                    stderr="Execution cancelled: user confirmation is required.",
                )
            )

        if prepared.safety.level == SafetyLevel.BLOCKED:
            result = ExecutionResult(
                status=ExecutionStatus.BLOCKED,
                safety=prepared.safety,
                stderr="Execution denied by the safety checker.",
            )
        else:
            directory = prepared.context.working_directory
            result = execute_command(
                prepared.generated.command,
                confirmed=True,
                confirmed_safety=prepared.safety,
                cwd=Path(directory) if directory else None,
            )

        if result.status == ExecutionStatus.CANCELLED:
            return ExecutionOutcome(result=result)

        history_error: str | None = None
        try:
            self.record_outcome(prepared, result)
        except Exception as exc:
            history_error = str(exc)

        return ExecutionOutcome(result=result, history_error=history_error)

    def record_outcome(
        self,
        prepared: PreparedCommand,
        result: ExecutionResult,
    ) -> HistoryRecord | None:
        """Persist one PA03 history record for a finished request.

        The record is built from the snapshot captured when the command was
        prepared and from the execution result, and is appended exactly once; a
        second call for the same request writes nothing and returns ``None``.
        """
        if prepared.context is None:
            raise ValueError("prepared command has no environment context snapshot")
        return self._history_recorder.record(
            prompt=prepared.generated.prompt,
            command=prepared.generated.command,
            explanation=prepared.generated.explanation or None,
            context=prepared.context,
            result=result,
            matches=result.safety.matched_rules,
        )
