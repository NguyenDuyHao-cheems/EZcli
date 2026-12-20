"""Application service coordinating EZcli command generation."""

from dataclasses import dataclass

from ezcli.context import get_environment_context
from ezcli.domain.models import (
    EnvironmentContext,
    ExecutionResult,
    GeneratedCommand,
    SafetyResult,
)
from ezcli.llm import LLMClient, OllamaClient
from ezcli.safety import check_command
from ezcli.storage import (
    HistoryEntryView,
    HistoryRecord,
    HistoryRecorder,
    create_history_recorder,
)


@dataclass(frozen=True)
class PreparedCommand:
    """A generated command together with its safety assessment."""

    generated: GeneratedCommand
    safety: SafetyResult
    context: EnvironmentContext | None = None


class CommandService:
    """Coordinate command generation, safety checking, and history."""

    def __init__(
        self,
        llm_client: LLMClient | None = None,
        history_recorder: HistoryRecorder | None = None,
    ) -> None:
        self._llm_client = llm_client or OllamaClient()
        self._history_recorder = history_recorder or create_history_recorder()
        self.history_view = HistoryEntryView(self._history_recorder.history)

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

    def explain_command(self, command: str) -> str:
        """Generate an explanation only when explicitly requested."""
        result = self._llm_client.explain(command)
        if not result.success:
            raise RuntimeError(result.error)
        explanation = result.content.strip()
        if not explanation:
            raise RuntimeError("Ollama returned an empty explanation.")
        return explanation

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
        )
