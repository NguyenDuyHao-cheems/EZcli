"""History service .
Read-only: lists, searches and looks up entries of ``history.json``. It never
writes, so a corrupt file is reported (``StorageError``) and left untouched.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

from ezcli.storage.fuzzy import Haystack, make_haystack, query_tokens, score
from ezcli.storage.history_store import HistoryRecord, HistoryStore
from ezcli.storage.json_store import JsonStore


@dataclass(frozen=True)
class _Indexed:
    record: HistoryRecord
    haystack: Haystack


type _Signature = tuple[int, int, int]


class HistoryService:
    def __init__(self, store: HistoryStore) -> None:
        self._store = store
        self._lock = threading.Lock()
        self._signature: _Signature | None = None
        self._indexed: list[_Indexed] = []
        self._by_id: dict[str, HistoryRecord] = {}

    # ------------------------------------------------------------------ public
    def list_entries(self) -> list[HistoryRecord]:
        """All entries, newest first; ``[]`` when the file is missing or empty."""
        return [item.record for item in self._snapshot()]

    def search_entries(self, query: str, *, ranked: bool = True) -> list[HistoryRecord]:
        """Fuzzy search over ``prompt`` and ``command``.

        A blank ``query`` returns the same as :meth:`list_entries`. Otherwise every
        query word must match (accents and case ignored, small typos tolerated).
        ``ranked=True`` orders by relevance, ties newest first; ``ranked=False``
        keeps the newest-first order and only filters.
        """
        snapshot = self._snapshot()
        tokens = query_tokens(query)
        if not tokens:
            return [item.record for item in snapshot]
        scored = [(score(tokens, item.haystack), item) for item in snapshot]
        hits = [(value, item) for value, item in scored if value > 0.0]
        if ranked:
            hits = sorted(hits, key=lambda pair: -pair[0])
        return [item.record for _, item in hits]

    def get_entry(self, history_id: str) -> HistoryRecord | None:
        """One entry by ``history_id``, or ``None`` if there is no such entry."""
        self._snapshot()
        return self._by_id.get(history_id)

    # ---------------------------------------------------------------- internals
    def _current_signature(self) -> _Signature | None:
        try:
            stat = Path(self._store.path).stat()
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size, stat.st_ino)

    def _snapshot(self) -> list[_Indexed]:
        with self._lock:
            before = self._current_signature()
            if before is not None and before == self._signature:
                return self._indexed
            records = self._store.load()
            ordered = sorted(
                enumerate(records),
                key=lambda pair: (pair[1].timestamp, pair[0]),
                reverse=True,
            )
            self._indexed = [
                _Indexed(
                    record=record,
                    haystack=make_haystack(record.prompt, record.command),
                )
                for _, record in ordered
            ]
            self._by_id = {record.history_id: record for record in records}
            self._signature = before
            return self._indexed


def create_history_service(
    store: JsonStore | None = None, history_path: Path | None = None
) -> HistoryService:
    """Service over the default ``history.json`` (same file the recorder writes)."""
    return HistoryService(HistoryStore(store or JsonStore(), history_path))
