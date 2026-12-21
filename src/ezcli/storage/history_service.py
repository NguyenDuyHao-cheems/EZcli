"""History service for UC02 (ui_contract.md §3.2, storage_contract.md §13).

Read-only: lists, searches and looks up entries of ``history.json``. It never
writes or creates the file (a missing file is an empty history), so a corrupt file
is reported (``StorageError``) and left untouched.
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


type _Signature = tuple[int, int, int, int, int]


class HistoryService:
    """Newest-first listing, fuzzy search and detail lookup for the History screen.

    Entries are the PA03 ``HistoryRecord``
    because the detail view needs ``history_id``, ``stdout``, ``stderr`` and the
    working directory.

    The parsed and pre-folded entries are cached and reused while ``history.json``
    is unchanged, so filtering while the user types does not re-read the file.
    """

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
            # ``sorted`` is stable, so equal scores keep the newest-first order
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
        # ctime and mode change on chmod/chown, so a revoked permission invalidates the
        # snapshot and the next call surfaces the storage layer's StorageError.
        return (
            stat.st_mtime_ns,
            stat.st_ctime_ns,
            stat.st_mode,
            stat.st_size,
            stat.st_ino,
        )

    def _snapshot(self) -> list[_Indexed]:
        with self._lock:
            before = self._current_signature()
            if before is not None and before == self._signature:
                return self._indexed
            records = self._store.load_snapshot()  # raises StorageError; never writes
            # newest first by recorded time; for equal times, the later write wins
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
            # A missing file has no signature and is therefore never cached.
            self._signature = before
            return self._indexed


def create_history_service(
    store: JsonStore | None = None, history_path: Path | None = None
) -> HistoryService:
    """Service over the default ``history.json`` (same file the recorder writes)."""
    return HistoryService(HistoryStore(store or JsonStore(), history_path))
