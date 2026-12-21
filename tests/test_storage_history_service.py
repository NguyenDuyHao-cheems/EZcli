"""HistoryService (UC02 backend) and the fuzzy helpers behind it."""

from __future__ import annotations

import dataclasses
import json
import os
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

from ezcli.storage import (
    HistoryRecord,
    HistoryService,
    HistoryStore,
    JsonStore,
    StorageErrorCode,
    StorageReadError,
    StorageValidationError,
    create_history_service,
)
from ezcli.storage.fuzzy import (
    edit_distance_within,
    fold,
    make_haystack,
    query_tokens,
    score,
    score_token,
)

FIXTURES = Path(__file__).parent / "fixtures" / "storage"


def fixture_records() -> list[HistoryRecord]:
    data = json.loads((FIXTURES / "valid" / "history.json").read_text(encoding="utf-8"))
    return [HistoryRecord.from_dict(entry) for entry in data]


BASE = fixture_records()[0]  # safe/success, no rule matches


def rec(prompt: str, command: str, minutes: int = 0) -> HistoryRecord:
    """A valid record with the given text, recorded ``minutes`` after the base one."""
    shift = timedelta(minutes=minutes)
    context_id = str(uuid.uuid4())
    return dataclasses.replace(
        BASE,
        history_id=str(uuid.uuid4()),
        context_id=context_id,
        prompt=prompt,
        command=command,
        timestamp=BASE.timestamp + shift,
        context=dataclasses.replace(
            BASE.context,
            context_id=context_id,
            captured_at=BASE.context.captured_at + shift,
        ),
    )


def service_with(tmp_path: Path, records: list[HistoryRecord]) -> HistoryService:
    path = tmp_path / "history.json"
    path.write_text(json.dumps([r.to_dict() for r in records]), encoding="utf-8")
    return HistoryService(HistoryStore(JsonStore(), path))


def fixture_service(tmp_path: Path) -> HistoryService:
    return service_with(tmp_path, fixture_records())


def prompts(records: list[HistoryRecord]) -> list[str]:
    return [r.prompt for r in records]


# ---------------------------------------------------------------- list_entries
def test_missing_file_gives_an_empty_list_without_error(tmp_path: Path) -> None:
    service = create_history_service(history_path=tmp_path / "history.json")
    assert service.list_entries() == []
    assert service.search_entries("anything") == []
    assert service.get_entry(str(uuid.uuid4())) is None


def test_empty_array_gives_an_empty_list(tmp_path: Path) -> None:
    assert service_with(tmp_path, []).list_entries() == []


def test_entries_are_listed_newest_first(tmp_path: Path) -> None:
    older, middle, newest = rec("a", "ls", 0), rec("b", "pwd", 10), rec("c", "df", 20)
    service = service_with(tmp_path, [middle, newest, older])  # file order is shuffled
    assert [r.history_id for r in service.list_entries()] == [
        newest.history_id,
        middle.history_id,
        older.history_id,
    ]


def test_equal_timestamps_put_the_later_write_first(tmp_path: Path) -> None:
    first, second = rec("a", "ls", 5), rec("b", "pwd", 5)
    service = service_with(tmp_path, [first, second])
    assert service.list_entries()[0].history_id == second.history_id


def test_fixture_history_is_listed_by_recorded_time(tmp_path: Path) -> None:
    listed = fixture_service(tmp_path).list_entries()
    times = [r.timestamp for r in listed]
    assert times == sorted(times, reverse=True)
    assert len(listed) == 7


# ------------------------------------------------------------- search: basics
@pytest.mark.parametrize("query", ["", "   ", "\t\n"])
def test_blank_query_is_the_same_as_list(tmp_path: Path, query: str) -> None:
    service = fixture_service(tmp_path)
    assert service.search_entries(query) == service.list_entries()


def test_no_match_returns_an_empty_list(tmp_path: Path) -> None:
    assert fixture_service(tmp_path).search_entries("zzzzqq") == []


def test_search_matches_prompt_and_command(tmp_path: Path) -> None:
    service = fixture_service(tmp_path)
    by_prompt = service.search_entries("dung luong")
    assert prompts(by_prompt) == ["Hiển thị dung lượng đĩa còn trống"]
    by_command = service.search_entries("sort -rh")
    assert prompts(by_command) == ["tim thu muc lon nhat"]


@pytest.mark.parametrize(
    "query", ["tim thu muc", "TÌM THƯ MỤC", "tìm thu mục", "Tim Thu Muc lon"]
)
def test_accents_and_case_are_ignored_in_both_directions(
    tmp_path: Path, query: str
) -> None:
    # the stored prompt is "tim thu muc lon nhat" (no accents)
    assert "tim thu muc lon nhat" in prompts(
        fixture_service(tmp_path).search_entries(query)
    )


def test_accented_prompt_is_found_without_accents_and_d_bar_is_folded(
    tmp_path: Path,
) -> None:
    service = fixture_service(tmp_path)
    assert "Tìm file log lớn hơn 50MB trong /var/log" in prompts(
        service.search_entries("tim file log lon")
    )
    assert "Hiển thị dung lượng đĩa còn trống" in prompts(service.search_entries("dia"))
    assert "Hiển thị dung lượng đĩa còn trống" in prompts(service.search_entries("ĐĨA"))


def test_every_query_word_must_match(tmp_path: Path) -> None:
    service = fixture_service(tmp_path)
    assert prompts(service.search_entries("log sudo")) == [
        "Tìm file log lớn hơn 50MB trong /var/log"
    ]
    assert service.search_entries("log docker") == []


def test_query_with_regex_or_odd_characters_is_just_text(tmp_path: Path) -> None:
    service = service_with(tmp_path, [rec("tìm (a+b) [x]", "grep -r 'a.*b' .")])
    for query in ("(", "[x]", "a+b", "\\", ".*", "'", "🙂"):
        service.search_entries(query)  # must not raise
    assert len(service.search_entries("(a+b)")) == 1
    assert service.search_entries("zz(") == []


# -------------------------------------------------------------------- typos
def test_a_swapped_letter_in_a_longer_word_still_matches(tmp_path: Path) -> None:
    service = service_with(tmp_path, [rec("chạy container", "docker ps")])
    assert len(service.search_entries("dokcer")) == 1  # transposition
    assert len(service.search_entries("dockr")) == 1  # missing letter
    assert len(service.search_entries("dockker")) == 1  # extra letter


def test_short_words_do_not_get_typo_tolerance(tmp_path: Path) -> None:
    service = service_with(tmp_path, [rec("trạng thái", "git status")])
    assert service.search_entries("gti") == []
    assert len(service.search_entries("git")) == 1


def test_long_words_tolerate_two_typos(tmp_path: Path) -> None:
    service = service_with(tmp_path, [rec("kiểm tra", "systemctl status ssh")])
    assert len(service.search_entries("systmectl")) == 1


def test_unrelated_words_are_not_matched_by_typo_tolerance(tmp_path: Path) -> None:
    service = service_with(tmp_path, [rec("liệt kê", "ls -la")])
    assert service.search_entries("docker") == []
    assert service.search_entries("kernel") == []


# ------------------------------------------------------------------ ranking
def test_results_are_ranked_by_relevance_then_newest(tmp_path: Path) -> None:
    typo = rec("a", "dokcer ps", 30)  # newest but only a typo match
    mid_word = rec("b", "nodocker run", 20)  # substring inside a word
    word_start_old = rec("c", "docker ps", 0)
    word_start_new = rec("d", "docker run", 10)
    service = service_with(tmp_path, [typo, mid_word, word_start_old, word_start_new])
    assert [r.prompt for r in service.search_entries("docker")] == ["d", "c", "b", "a"]


def test_unranked_search_only_filters_and_keeps_newest_first(tmp_path: Path) -> None:
    typo = rec("a", "dokcer ps", 30)
    word_start = rec("b", "docker ps", 0)
    service = service_with(tmp_path, [word_start, typo])
    assert [r.prompt for r in service.search_entries("docker", ranked=False)] == [
        "a",
        "b",
    ]


def test_search_results_are_a_subset_of_the_listing(tmp_path: Path) -> None:
    service = fixture_service(tmp_path)
    listed = service.list_entries()
    for query in ("log", "tim", "du", "ls", "xyz"):
        assert all(r in listed for r in service.search_entries(query))


# ---------------------------------------------------------------- get_entry
def test_get_entry_returns_the_full_detail_for_reload(tmp_path: Path) -> None:
    service = fixture_service(tmp_path)
    failed = next(r for r in service.list_entries() if r.status.value == "failed")
    detail = service.get_entry(failed.history_id)
    assert detail == failed
    assert detail is not None
    assert detail.stderr is not None
    assert detail.exit_code == 2
    assert detail.context.working_directory
    assert "\n" not in detail.command  # safe to hand to prepare_existing_command
    assert detail.prompt


def test_get_entry_for_an_unknown_id_is_none(tmp_path: Path) -> None:
    assert fixture_service(tmp_path).get_entry("not-an-id") is None


# ----------------------------------------------------------------- errors
@pytest.mark.parametrize("name", ["history_malformed.json", "history_empty_file.json"])
def test_corrupt_file_raises_and_is_never_modified(tmp_path: Path, name: str) -> None:
    path = tmp_path / "history.json"
    original = (FIXTURES / "invalid" / name).read_bytes()
    path.write_bytes(original)
    service = HistoryService(HistoryStore(JsonStore(), path))
    for call in (
        service.list_entries,
        lambda: service.search_entries("ls"),
        lambda: service.get_entry("x"),
    ):
        with pytest.raises(StorageReadError) as info:
            call()
        assert info.value.code is StorageErrorCode.JSON_MALFORMED
    assert path.read_bytes() == original


def test_file_written_by_the_old_store_is_reported_not_overwritten(
    tmp_path: Path,
) -> None:
    path = tmp_path / "history.json"
    original = (
        FIXTURES / "migration" / "history_legacy_v0_domain_entry.json"
    ).read_bytes()
    path.write_bytes(original)
    with pytest.raises(StorageValidationError):
        HistoryService(HistoryStore(JsonStore(), path)).list_entries()
    assert path.read_bytes() == original


def test_a_failed_read_is_not_cached(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_bytes(b"[")
    service = HistoryService(HistoryStore(JsonStore(), path))
    with pytest.raises(StorageReadError):
        service.list_entries()
    path.write_text("[]", encoding="utf-8")  # the user repairs the file
    assert service.list_entries() == []


# ------------------------------------------------------------------- cache
class CountingStore(HistoryStore):
    loads = 0

    def load_snapshot(self) -> list[HistoryRecord]:
        type(self).loads += 1
        return super().load_snapshot()


def test_unchanged_file_is_read_once_while_the_user_types(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    path.write_text(
        json.dumps([r.to_dict() for r in fixture_records()]), encoding="utf-8"
    )
    CountingStore.loads = 0
    service = HistoryService(CountingStore(JsonStore(), path))
    for query in ("l", "lo", "log", "log s"):
        service.search_entries(query)
    service.list_entries()
    service.get_entry("x")
    assert CountingStore.loads == 1


def test_a_new_record_appears_after_the_file_changes(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    store = HistoryStore(JsonStore(), path)
    service = HistoryService(store)
    assert service.list_entries() == []
    newest = rec("mới nhất", "echo moi", 60)
    store.append(newest)
    assert [r.history_id for r in service.list_entries()] == [newest.history_id]
    assert len(service.search_entries("moi")) == 1
    assert service.get_entry(newest.history_id) == newest


def test_fifo_eviction_is_visible_to_the_service(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    store = HistoryStore(JsonStore(), path, max_entries=lambda: 2)
    service = HistoryService(store)
    records = [rec(f"p{i}", f"echo {i}", i) for i in range(3)]
    for record in records:
        store.append(record)
        service.list_entries()  # populate the cache between writes
    assert [r.history_id for r in service.list_entries()] == [
        records[2].history_id,
        records[1].history_id,
    ]
    assert service.get_entry(records[0].history_id) is None


# -------------------------------------------------------------------- speed
def test_search_stays_fast_at_the_fifo_limit(tmp_path: Path) -> None:
    records = [
        rec(f"liệt kê tệp số {i}", f"ls -la /var/log/app{i} | grep error{i}", i)
        for i in range(1000)
    ]
    service = service_with(tmp_path, records)
    service.list_entries()  # warm the cache
    started = time.perf_counter()
    for query in ("liet ke tep", "grep error99", "kernl pnaic", "khong co gi"):
        service.search_entries(query)
    per_search = (time.perf_counter() - started) / 4
    assert per_search < 0.5  # generous bound; typically a few tens of ms


# ------------------------------------------------------------ fuzzy helpers
def test_fold_strips_accents_case_and_extra_spaces() -> None:
    assert fold("  Đường   DẪN  Ở đây ") == "duong dan o day"
    assert fold("Tiếng Việt: ƠÀẰỆ") == "tieng viet: oaae"


@pytest.mark.parametrize(
    ("a", "b", "limit", "expected"),
    [
        ("docker", "docker", 1, 0),
        ("docker", "dokcer", 1, 1),
        ("docker", "dockr", 1, 1),
        ("docker", "dockker", 1, 1),
        ("docker", "podman", 2, None),
        ("abc", "abcdef", 2, None),
        ("", "a", 1, 1),
    ],
)
def test_edit_distance_within(a: str, b: str, limit: int, expected: int | None) -> None:
    assert edit_distance_within(a, b, limit) == expected


def test_score_requires_every_token_and_orders_match_kinds() -> None:
    hay = make_haystack("tìm tệp log", "sudo find /var/log")
    assert score(query_tokens("log"), hay) == 1.0  # word start
    assert score(query_tokens("udo"), hay) == 0.9  # inside a word
    assert score(query_tokens("sudoo"), hay) == 0.6  # one typo
    assert score(query_tokens("log nothing"), hay) == 0.0
    assert score((), hay) == 0.0


# ------------------------------------------------- review fixes (PR #50 review)
class FirstWriteRacesTheRead(JsonStore):
    """Runs ``hook`` right after a read found no file (the reviewer's interleaving).

    ``load_existing`` is the read-only path; ``_initialise`` is where the old code
    created ``[]`` for a missing file, so the hook fires on either path.
    """

    def __init__(self, hook: object) -> None:
        super().__init__()
        self._hook = hook

    def _fire(self) -> None:
        hook, self._hook = self._hook, None
        if callable(hook):
            hook()

    def load_existing(self, path, *, validate=None):  # type: ignore[no-untyped-def]
        result = super().load_existing(path, validate=validate)
        if result is None:
            self._fire()
        return result

    def _initialise(self, path, default_factory, validate):  # type: ignore[no-untyped-def]
        self._fire()
        return super()._initialise(path, default_factory, validate)


def test_reading_a_missing_history_never_creates_the_file(tmp_path: Path) -> None:
    path = tmp_path / "history.json"
    service = HistoryService(HistoryStore(JsonStore(), path))
    assert service.list_entries() == []
    assert service.search_entries("ls") == []
    assert service.get_entry("x") is None
    assert not path.exists()


def test_first_read_racing_the_first_write_does_not_erase_the_entry(
    tmp_path: Path,
) -> None:
    path = tmp_path / "history.json"
    writer = HistoryStore(JsonStore(), path)
    first = rec("list files", "ls -la")
    service = HistoryService(
        HistoryStore(FirstWriteRacesTheRead(lambda: writer.append(first)), path)
    )

    assert service.list_entries() == []  # the snapshot predates the write
    assert [r.history_id for r in HistoryStore(JsonStore(), path).load()] == [
        first.history_id
    ]
    assert [r.history_id for r in service.list_entries()] == [first.history_id]


@pytest.mark.skipif(
    os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permissions and a non-root user",
)
def test_revoked_read_permission_is_not_masked_by_the_cache(tmp_path: Path) -> None:
    service = fixture_service(tmp_path)
    path = tmp_path / "history.json"
    assert service.list_entries()  # now cached
    path.chmod(0o000)
    try:
        with pytest.raises(StorageReadError) as raised:
            service.list_entries()
        assert raised.value.code == StorageErrorCode.PERMISSION_DENIED
        with pytest.raises(StorageReadError):
            service.get_entry("x")
    finally:
        path.chmod(0o600)
    assert service.list_entries()  # readable again, loaded afresh


def test_the_cache_signature_changes_with_the_file_mode(tmp_path: Path) -> None:
    service = fixture_service(tmp_path)
    path = tmp_path / "history.json"
    before = service._current_signature()
    path.chmod(0o640 if os.name != "nt" else 0o444)
    after = service._current_signature()
    assert before != after


def test_a_word_boundary_occurrence_beats_an_earlier_mid_word_one() -> None:
    assert score_token("docker", make_haystack("nodocker docker")) == 1.0
    assert score_token("docker", make_haystack("nodocker")) < 1.0
    assert score_token("docker", make_haystack("docker nodocker")) == 1.0


def test_search_ranks_the_strongest_occurrence_not_the_first(tmp_path: Path) -> None:
    strong_old = rec("old", "nodocker docker", 0)  # second hit starts a word
    weak_new = rec("new", "nodocker run", 10)  # only a mid-word hit
    service = service_with(tmp_path, [strong_old, weak_new])
    assert [r.prompt for r in service.search_entries("docker")] == ["old", "new"]
