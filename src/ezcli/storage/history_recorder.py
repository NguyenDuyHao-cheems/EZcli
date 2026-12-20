"""One-call history recording for the application layer (storage_contract.md §12).

``application`` and ``tui`` call :meth:`HistoryRecorder.record` once per finished or
refused request. It builds one PA03 ``HistoryRecord`` (config id and model name come
from ``config.json``) and appends it exactly once.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from datetime import datetime
from pathlib import Path

from ezcli.domain.models import EnvironmentContext, ExecutionResult
from ezcli.storage.config_store import ConfigStore
from ezcli.storage.history_mapping import RuleMatchLike, build_history_record
from ezcli.storage.history_store import HistoryRecord, HistoryStore
from ezcli.storage.json_store import JsonStore


def _local_now() -> datetime:
    return datetime.now().astimezone()


class HistoryRecorder:
    """Build and append a history record for one request, at most once."""

    def __init__(
        self,
        history: HistoryStore,
        config: ConfigStore,
        *,
        clock: Callable[[], datetime] = _local_now,
    ) -> None:
        self._history = history
        self._config = config
        self._clock = clock
        self._recorded: set[str] = set()

    @property
    def history(self) -> HistoryStore:
        """The underlying store, for read access (listing history)."""
        return self._history

    def record(
        self,
        *,
        prompt: str,
        command: str,
        explanation: str | None,
        context: EnvironmentContext,
        result: ExecutionResult,
        matches: Sequence[RuleMatchLike] = (),
    ) -> HistoryRecord | None:
        """Append one record; return ``None`` if this request was already recorded.

        A request is identified by its ``context.context_id`` (one snapshot per
        prepared command), so a second call for the same request writes nothing.
        Call it *after* the command finished or was refused, so ``timestamp`` is not
        earlier than the rule evaluation. Storage errors propagate and the request is
        not marked as recorded, so the caller may retry.
        """
        if context.context_id in self._recorded:
            return None
        config = self._config.load()
        record = build_history_record(
            prompt=prompt,
            command=command,
            explanation=explanation,
            context=context,
            result=result,
            config_id=config.config_id,
            model_name=config.model_name,
            recorded_at=self._clock(),
            matches=matches,
        )
        self._history.append(record)
        self._recorded.add(context.context_id)
        return record


def create_history_recorder(
    store: JsonStore | None = None,
    *,
    config_path: Path | None = None,
    history_path: Path | None = None,
    rule_ids: Callable[[], Collection[str]] | None = None,
    on_evicted: Callable[[Sequence[str]], None] | None = None,
    clock: Callable[[], datetime] = _local_now,
) -> HistoryRecorder:
    """Wire ``HistoryStore`` and ``ConfigStore`` with the default PA03 locations.

    FIFO follows ``config.max_history_entries``; ``config_id`` is checked against
    ``config.json``; pass ``rule_ids`` once ``safety_rules.json`` has a store.
    """
    shared = store if store is not None else JsonStore()
    config = ConfigStore(shared, config_path, clock=clock)
    history = HistoryStore(
        shared,
        history_path,
        max_entries=lambda: config.load().max_history_entries,
        config_id=lambda: config.load().config_id,
        rule_ids=rule_ids,
        on_evicted=on_evicted,
    )
    return HistoryRecorder(history, config, clock=clock)
