"""Playlists: reading a list, its link rules, and adding its videos to the queue."""

import json
from pathlib import Path

from app.core.filenames import sanitize_filename

from app.core.manager import QUEUED
from app.core.models import ConnectionMode, DownloadMode, PlaylistItem
from app.engine.errors import EngineError, ErrorKind, classify
from app.engine.ytdlp import PLAYLIST_LIMIT, parse_video_info
from app.infra.settings import Settings
from app.sites.youtube.rules import LinkKind, link_kind, unsupported_list
from tests.test_downloads_list import URL, nothing  # noqa: F401
from tests.test_downloads_list import world  # noqa: F401  (the fixture)
from tests.test_queue import go, names

YT = "https://www.youtube.com"


def listing(entries, **extra):
    return json.dumps({"_type": "playlist", "id": "PL1", "title": "My list",
                       "entries": entries, **extra})


def entry(n, **extra):
    return {"id": f"id{n}", "title": f"Video {n}", "duration": 60 + n,
            "url": f"{YT}/watch?v=id{n}", **extra}


def read(output):
    try:
        parse_video_info(output)
    except EngineError as error:
        assert error.kind is ErrorKind.PLAYLIST
        return error.playlist
    raise AssertionError("not a playlist")


def test_a_playlist_is_read_with_titles_lengths_and_links():
    playlist = read(listing([entry(1), entry(2)]))
    assert playlist.title == "My list" and playlist.playlist_id == "PL1"
    first, second = playlist.entries
    assert (first.position, first.video_id, first.title) == (1, "id1", "Video 1")
    assert first.duration_seconds == 61 and first.url.endswith("id1")
    assert second.position == 2 and first.unavailable is None


def test_private_and_deleted_videos_are_marked_and_still_counted():
    playlist = read(listing([
        entry(1), {"id": "x", "title": "[Private video]"},
        {"id": "y", "title": "[Deleted video]", "url": None}, entry(4)]))
    assert [e.unavailable for e in playlist.entries] == [
        None, "Private video", "Deleted video", None]
    assert [e.position for e in playlist.entries] == [1, 2, 3, 4]


def test_a_youtube_entry_without_a_link_gets_a_watch_link():
    playlist = read(listing([{"id": "abc", "title": "T", "ie_key": "Youtube"}]))
    assert playlist.entries[0].url == f"{YT}/watch?v=abc"


def test_a_list_longer_than_the_limit_is_cut_and_says_so():
    many = [entry(n) for n in range(1, PLAYLIST_LIMIT + 2)]
    playlist = read(listing(many))
    assert len(playlist.entries) == PLAYLIST_LIMIT and playlist.more_than_limit
    assert not read(listing(many[:5])).more_than_limit


def test_link_kinds_are_worked_out_from_the_address_alone():
    assert link_kind(f"{YT}/watch?v=a")[0] is LinkKind.VIDEO
    assert link_kind(f"{YT}/playlist?list=PL1") == (LinkKind.LIST, "PL1")
    assert link_kind(f"{YT}/watch?v=a&list=PL1") == (LinkKind.BOTH, "PL1")
    assert link_kind("https://youtu.be/a?list=PL1") == (LinkKind.BOTH, "PL1")
    assert link_kind("not a link")[0] is LinkKind.VIDEO


def test_mixes_and_account_lists_are_refused_before_any_request():
    assert "Mix" in unsupported_list("RDabc")
    assert "sign-in" in unsupported_list("WL")
    assert "sign-in" in unsupported_list("LL")
    assert unsupported_list("PL1") is None and unsupported_list(None) is None


def test_one_videos_problems_are_told_apart_from_site_wide_ones():
    assert classify("ERROR: Sign in to confirm your age") is ErrorKind.AGE_RESTRICTED
    assert classify("ERROR: Private video. Sign in if you've been granted "
                    "access") is ErrorKind.PRIVATE
    assert classify("ERROR: Join this channel to get access to members-only "
                    "content") is ErrorKind.MEMBERS_ONLY
    assert classify("ERROR: This playlist is private") is ErrorKind.PRIVATE_PLAYLIST
    assert classify("ERROR: Sign in to confirm you're not a bot") is ErrorKind.SIGN_IN_REQUIRED


def items(folder, count=3, **extra):
    return [PlaylistItem(
        source_id="video_link", url=f"{URL}&n={n}", title=f"Video {n}",
        name=f"Video {n}", folder=folder, mode=DownloadMode.VIDEO_AUDIO,
        max_quality=720, output="original", connection=ConnectionMode.DIRECT,
        playlist_id="PL1", playlist_title="My list", position=n, total=count,
        **extra) for n in range(1, count + 1)]


def test_playlist_videos_join_the_queue_in_order_and_show_first_on_top(world):
    folder = world.folder / "My list"
    added, skipped = world.manager.add_playlist(items(folder))
    assert (added, skipped) == (3, 0)
    assert names(world) == ["Video 1", "Video 2", "Video 3"]
    assert [r.request.name for r in world.manager.records[:3]] == [
        "Video 1", "Video 2", "Video 3"]
    record = world.manager.records[0]
    assert (record.playlist_id, record.playlist_title) == ("PL1", "My list")
    assert (record.playlist_pos, record.playlist_total) == (1, 3)
    assert record.request.folder == folder


def test_the_first_playlist_video_starts_and_the_rest_wait_the_gap(world):
    world.manager.add_playlist(items(world.folder / "L"))
    first = world.manager.next_job(nothing, nothing)
    assert callable(first)
    go(world, first, "ok")
    assert world.manager.next_job(nothing, nothing) is None   # the gap
    assert len(world.manager.queue) == 2
    world.now += world.manager.gap_seconds
    assert world.manager.next_job(nothing, nothing) is not None


def test_a_failed_video_does_not_stop_the_others(world):
    world.manager.add_playlist(items(world.folder / "L"))
    result = go(world, world.manager.next_job(nothing, nothing),
                "ERROR: Sign in to confirm your age")
    assert result.record.error_kind == ErrorKind.AGE_RESTRICTED.name
    assert not world.manager.active_holds()
    world.now += world.manager.gap_seconds
    assert world.manager.next_job(nothing, nothing) is not None


def test_a_video_already_waiting_is_skipped_not_added_twice(world):
    folder = world.folder / "L"
    assert world.manager.add_playlist(items(folder, 2)) == (2, 0)
    assert world.manager.add_playlist(items(folder, 3)) == (1, 2)
    assert len(world.manager.queue) == 3


def test_playlist_details_survive_a_restart(world):
    world.manager.add_playlist(items(world.folder / "L", 2))
    again = type(world.manager)(world.engine, world.manager._history,
                                world.settings, world.manager._clock)
    again.load()
    first = again.records[0]
    assert (first.playlist_title, first.playlist_pos, first.playlist_total) == (
        "My list", 1, 2)
    assert again.queue_paused  # nothing starts by itself after reopening


def test_what_the_list_knows_about_a_video(world):
    folder = world.folder / "L"
    assert world.manager.video_status(f"{URL}&n=1", folder) is None
    world.manager.add_playlist(items(folder, 2))
    assert world.manager.video_status(f"{URL}&n=1", folder) == "list"
    assert world.manager.video_status(f"{URL}&n=1", world.folder / "other") is None


def test_the_wait_between_downloads_is_a_setting(world, tmp_path):
    settings = Settings(tmp_path / "s.json")
    assert settings.gap_seconds == 10 and settings.playlist_page_size == 15
    settings.gap_seconds = -5         # below Off
    settings.playlist_page_size = 500
    assert settings.gap_seconds == 0 and settings.playlist_page_size == 50
    settings.gap_seconds = 120        # above the longest wait
    assert settings.gap_seconds == 55
    settings.gap_seconds = 25
    assert Settings(tmp_path / "s.json").gap_seconds == 25
    world.settings.gap_seconds = 12
    world.manager.add_playlist(items(world.folder / "L", 2))
    go(world, world.manager.next_job(nothing, nothing), "ok")
    world.now += 12
    assert world.manager.next_job(nothing, nothing) is not None


def test_a_playlist_item_with_an_old_database_still_loads(tmp_path):
    import sqlite3
    from app.infra.history import HistoryStore
    path = tmp_path / "h.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE downloads (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                       "source_id TEXT, title TEXT, url TEXT, folder TEXT)")
    connection.commit()
    connection.close()
    HistoryStore(path)  # opening it adds the new columns
    connection = sqlite3.connect(path)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(downloads)")}
    assert {"playlist_id", "playlist_title", "playlist_pos", "playlist_total"} <= columns


# ----- the selection logic behind the item list -----

from app.core.models import PlaylistEntry, PlaylistInfo  # noqa: E402
from app.core.playlist_view import (  # noqa: E402
    BIG_LIST, Marker, PlaylistChoice, minutes_text)


def info_of(*ids, title="List"):
    entries = []
    for n, key in enumerate(ids, start=1):
        unavailable = "Private video" if key == "private" else None
        entries.append(PlaylistEntry(
            n, key, f"Title {key}" if not unavailable else "[Private video]",
            f"{YT}/watch?v={key}", 60.0, unavailable))
    return PlaylistInfo("PL1", title, tuple(entries))


def choice_of(*ids, marks=None, size=15):
    marks = marks or {}
    return PlaylistChoice(info_of(*ids), Path("/x/List"),
                          lambda entry, folder: marks.get(entry.video_id), size)


def test_new_videos_are_ticked_and_unusable_ones_cannot_be():
    choice = choice_of("a", "private", "a", "b")
    rows = {r.entry.position: r for r in choice.rows}
    assert not rows[2].selectable and rows[2].note == "Private video"
    assert not rows[3].selectable and rows[3].note == "Repeat of #1"
    assert [choice.is_ticked(p) for p in (1, 2, 3, 4)] == [True, False, False, True]
    choice.tick(2, True)
    choice.tick(3, True)
    assert choice.selected_count == 2     # nothing changed


def test_marks_and_what_they_allow():
    marks = {"a": Marker.IN_LIST, "b": Marker.DOWNLOADED, "c": Marker.FILE,
             "d": Marker.NEW}
    choice = choice_of("a", "b", "c", "d", "e", marks=marks)
    assert [choice.is_ticked(p) for p in range(1, 6)] == [
        False, False, False, True, True]
    choice.tick(1, True)                  # already in the list: never
    assert not choice.is_ticked(1)
    choice.tick(2, True)                  # downloaded before: another copy is ok
    assert choice.is_ticked(2)
    choice.select_all()
    assert choice.selected_count == 2     # not those in the list, downloaded or found
    choice.tick(2, True)
    choice.tick(3, True)
    assert choice.selected_count == 4     # by hand, another copy is fine
    choice.select_new()
    assert {p for p in range(1, 6) if choice.is_ticked(p)} == {4, 5}
    choice.select_none()
    assert choice.counter_text() == "0 of 5 selected"


def test_pages_hold_fifteen_videos_by_default_and_the_last_has_the_rest():
    choice = choice_of(*[f"v{n}" for n in range(42)])
    assert choice.page_count == 3
    assert [len(choice.page_rows())] == [15]
    choice.go_to_page(2)
    assert len(choice.page_rows()) == 12
    assert choice.page_text() == "Page 3 of 3 · videos 31-42 of 42"
    choice.go_to_page(99)
    assert choice.page == 2
    choice.set_page_size(10)
    assert choice.page_count == 5 and choice.page == 3   # still shows video 31
    assert choice.counter_text() == "42 of 42 selected"   # all pages count


def test_names_are_the_titles_unless_changed_and_may_be_numbered():
    choice = choice_of("a", "b", "c")
    assert choice.file_name(1, numbered=False) == "Title a"
    assert choice.file_name(2, numbered=True) == "02 - Title b"
    choice.set_name(2, "My own: name?")
    assert choice.name_text(2) == "My own: name?"
    assert choice.file_name(2, numbered=False) == sanitize("My own: name?")
    choice.set_name(2, "")                # empty: back to the title
    assert choice.name_text(2) == "Title b"
    big = choice_of(*[f"v{n}" for n in range(120)])
    assert big.file_name(7, numbered=True).startswith("007 - ")


def sanitize(text):
    from app.core.filenames import sanitize_filename
    return sanitize_filename(text)


def test_the_items_added_follow_the_choices():
    choice = choice_of("a", "b", "c")
    choice.tick(2, False)
    folder = Path("/x/List")
    built = choice.items("youtube", folder, DownloadMode.AUDIO_ONLY, 720, "mp3",
                         ConnectionMode.DIRECT, numbered=True)
    assert [i.name for i in built] == ["01 - Title a", "03 - Title c"]
    assert [i.position for i in built] == [1, 3] and built[0].total == 3
    assert all(i.max_quality is None and i.output == "mp3" for i in built)
    video = choice.items("youtube", folder, DownloadMode.VIDEO_AUDIO, 720, "mp4",
                         ConnectionMode.DIRECT, numbered=False)
    assert video[0].max_quality == 720 and video[0].output == "mp4"


def test_changing_the_folder_looks_the_marks_up_again():
    seen = {}
    info = info_of("a", "b")
    choice = PlaylistChoice(
        info, Path("/x/one"),
        lambda entry, folder: seen.get((entry.video_id, str(folder))))
    assert choice.selected_count == 2
    seen[("a", str(Path("/x/two")))] = Marker.IN_LIST
    choice.set_folder(Path("/x/two"))
    assert choice.selected_count == 1 and not choice.is_ticked(1)


def test_a_long_selection_gets_a_time_note_using_the_wait_setting():
    assert minutes_text(BIG_LIST, 30) is None
    assert "16 minutes" in minutes_text(31, 30)
    assert "10 s" in minutes_text(60, 10)


def test_test_server_writes_a_playlist_of_the_media_files(tmp_path):
    import importlib.util
    path = Path(__file__).parent.parent / "scripts" / "flaky_server.py"
    spec = importlib.util.spec_from_file_location("flaky_server", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    (tmp_path / "a b.mp4").write_bytes(b"x")
    (tmp_path / "c.mp3").write_bytes(b"x")
    (tmp_path / "fail.txt").write_text("429")
    assert module.write_playlist(tmp_path, 8000) == 2
    text = (tmp_path / "playlist.xml").read_text()
    assert "http://127.0.0.1:8000/a%20b.mp4" in text and "fail.txt" not in text


def test_changing_the_folder_unticks_videos_that_are_now_marked(tmp_path):
    from app.core.models import PlaylistEntry, PlaylistInfo
    from app.core.playlist_view import Marker, PlaylistChoice
    entries = tuple(PlaylistEntry(i, f"id{i}", f"T{i}", f"http://x/{i}", None, None)
                    for i in (1, 2, 3))
    info = PlaylistInfo("pl", "List", entries, False)
    marked = {tmp_path / "old": {1: Marker.DOWNLOADED, 2: Marker.IN_LIST}}

    def find(entry, folder):
        return marked.get(folder, {}).get(entry.position)

    choice = PlaylistChoice(info, tmp_path / "new", find)
    assert choice.selected_count == 3
    choice.set_folder(tmp_path / "old")
    # 1 is now "Downloaded before" (unticked), 2 is in the list (can't be
    # ticked), 3 keeps its tick.
    assert [choice.is_ticked(i) for i in (1, 2, 3)] == [False, False, True]


def test_numbers_have_the_same_width_as_the_file_names(tmp_path):
    from app.core.models import PlaylistEntry, PlaylistInfo
    from app.core.playlist_view import PlaylistChoice
    entries = tuple(PlaylistEntry(i, f"id{i}", f"T{i}", f"http://x/{i}", None, None)
                    for i in range(1, 121))
    choice = PlaylistChoice(PlaylistInfo("p", "L", entries, False), tmp_path,
                            lambda e, f: None)
    assert choice.number_text(7) == "007"
    assert choice.file_name(7, True) == "007 - T7"


def test_status_looks_at_the_folder_and_whether_the_file_is_still_there(world):
    from app.core.models import RecordState
    folder = world.folder / "L"
    world.manager.add_playlist(items(folder, 1))
    record = world.manager.records[0]
    file = folder / "one.mp4"
    folder.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"x")
    record.state, record.file_path = RecordState.COMPLETE, file
    link = f"{URL}&n=1"
    assert world.manager.video_status(link, folder) == "done"
    assert world.manager.video_status(link, world.folder / "other") == "elsewhere"
    file.unlink()                                  # deleted: no mark at all
    assert world.manager.video_status(link, folder) is None


def test_a_video_downloaded_elsewhere_is_ticked_and_marks_follow_the_folder(tmp_path):
    marks = {"here": {1: Marker.DOWNLOADED, 2: Marker.ELSEWHERE}, "none": {}}

    def find(entry, folder):
        return marks[folder.name].get(entry.position)

    info = info_of("a", "b", "c")
    choice = PlaylistChoice(info, tmp_path / "none", find)
    assert choice.selected_count == 3
    choice.set_folder(tmp_path / "here")                  # 1 is now marked
    assert [choice.is_ticked(p) for p in (1, 2, 3)] == [False, True, True]
    choice.set_folder(tmp_path / "none")                  # back: ticked again
    assert [choice.is_ticked(p) for p in (1, 2, 3)] == [True, True, True]
    choice.set_folder(tmp_path / "here")
    choice.tick(1, True)                                  # my own choice stays
    choice.set_folder(tmp_path / "none")
    assert choice.is_ticked(1)
    choice.tick(1, False)
    choice.set_folder(tmp_path / "here")
    choice.set_folder(tmp_path / "none")
    assert not choice.is_ticked(1)                        # unticked by hand


def test_a_finished_download_whose_file_is_gone_counts_for_nothing_anywhere(world):
    from app.core.models import RecordState
    folder = world.folder / "L"
    world.manager.add_playlist(items(folder, 1))
    record = world.manager.records[0]
    file = folder / "one.mp4"
    folder.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"x")
    record.state, record.file_path = RecordState.COMPLETE, file
    assert world.manager.video_status(f"{URL}&n=1", world.folder / "other") == "elsewhere"
    file.unlink()
    assert world.manager.video_status(f"{URL}&n=1", world.folder / "other") is None


def test_new_means_not_in_the_previous_reading_of_the_playlist(tmp_path):
    from app.infra.seen_playlists import SeenPlaylists
    store = SeenPlaylists(tmp_path / "playlists.json")
    assert store.update("PL", ["a", "b"]) is None            # first reading
    assert store.update("PL", ["a", "b", "c"]) == {"a", "b"}  # c is new now
    again = SeenPlaylists(tmp_path / "playlists.json")        # survives a restart
    assert again.update("PL", ["a", "b", "c"]) == {"a", "b", "c"}
    assert again.update("", ["x"]) is None


def test_the_seen_playlists_file_is_kept_small(tmp_path):
    from app.infra.seen_playlists import MAX_PLAYLISTS, SeenPlaylists
    store = SeenPlaylists(tmp_path / "p.json")
    for n in range(MAX_PLAYLISTS + 5):
        store.update(f"PL{n}", ["a"])
    assert store.update("PL0", ["a"]) is None                  # forgotten
    assert store.update(f"PL{MAX_PLAYLISTS + 4}", ["a"]) == {"a"}


def test_the_planned_name_follows_numbering_and_edits():
    from app.core.playlist_view import planned_name
    assert planned_name(3, 12, "Song / One", "id", False) == sanitize_filename("Song / One")
    assert planned_name(3, 12, "Song", "id", True) == "03 - Song"
    assert planned_name(7, 120, "Song", "id", True) == "007 - Song"
    assert planned_name(1, 5, "", "vid", False) == "vid"


# ----- groups in the Downloads list (step 2) -----

def _record(n, playlist=None, state=None, percent=None, title=None, folder="/f"):
    from app.core.models import DownloadRecord, DownloadRequest, RecordState
    request = DownloadRequest(url=f"http://x/{n}", folder=Path(folder), name=f"v{n}")
    record = DownloadRecord(source_id="video_link", title=f"v{n}",
                            request=request, id=n)
    record.state = state or RecordState.UNFINISHED
    record.playlist_id = playlist
    record.playlist_title = title if playlist else None
    if percent is not None:
        record.downloaded, record.total = percent, 100
    return record


def test_neighbouring_videos_of_a_playlist_get_one_header():
    from app.core.groups import build_entries
    records = [_record(9), _record(8, "A", title="List A", folder="/x/Mine"),
               _record(7, "A", title="List A", folder="/x/Mine"),
               _record(6, "B", title="List B", folder="/x/Other"), _record(5)]
    entries = build_entries(records)
    assert [(e.record_id, e.is_header) for e in entries] == [
        (9, False), (None, True), (8, False), (7, False),
        (None, True), (6, False), (5, False)]
    header = entries[1].group
    assert header.title == "Mine" and header.key == 7   # the folder name
    assert header.record_ids == (8, 7)
    assert entries[0].group is None and entries[6].group is None


def test_the_same_playlist_added_twice_with_something_between_is_two_groups():
    from app.core.groups import build_entries
    records = [_record(4, "A"), _record(3), _record(2, "A"), _record(1, "A")]
    headers = [e.group for e in build_entries(records) if e.is_header]
    assert [g.record_ids for g in headers] == [(4,), (2, 1)]


def test_the_same_playlist_in_another_folder_is_another_group():
    from app.core.groups import build_entries
    records = [_record(4, "A", folder="/x/Two"), _record(3, "A", folder="/x/Two"),
               _record(2, "A", folder="/x/One"), _record(1, "A", folder="/x/one")]
    groups = [e.group for e in build_entries(records) if e.is_header]
    # One folder name in another letter case is the same folder (Windows).
    assert [(g.title, g.record_ids) for g in groups] == [
        ("Two", (4, 3)), ("One", (2, 1))]


def test_the_header_counts_finished_and_failed_videos_and_the_overall_progress():
    from app.core.groups import summarize
    from app.core.models import RecordState
    records = [_record(1, "A", RecordState.COMPLETE), _record(2, "A", percent=50),
               _record(3, "A", RecordState.ERROR), _record(4, "A")]
    summary = summarize(records)
    assert summary.text == "1 of 4 finished, 1 failed"
    assert summary.remaining == 3
    assert summary.percent == (100 + 50 + 0 + 0) / 4
    assert summarize([_record(1, "A", RecordState.COMPLETE)]).text == "1 of 1 finished"


def test_cancel_remaining_leaves_the_running_one_for_last():
    from app.core.groups import cancel_order
    from app.core.models import RecordState
    records = [_record(1, "A", RecordState.COMPLETE), _record(2, "A"),
               _record(3, "A"), _record(4, "A")]
    assert cancel_order(records, 2) == [3, 4, 2]
    assert cancel_order(records, None) == [2, 3, 4]


def test_search_finds_videos_by_playlist_name(world):
    from app.core.filters import RecordFilter
    record = _record(1, "A", title="Summer Mix", folder="/x/Holiday songs")
    assert RecordFilter(text="summer").matches(record, world.manager)
    assert RecordFilter(text="holiday").matches(record, world.manager)
    assert not RecordFilter(text="winter").matches(record, world.manager)


def test_folded_groups_are_remembered(tmp_path):
    settings = Settings(tmp_path / "s.json")
    assert settings.folded_groups == []
    settings.folded_groups = {7, 3}
    assert Settings(tmp_path / "s.json").folded_groups == [3, 7]
    (tmp_path / "s.json").write_text('{"folded_groups": [1, "x", true, 2]}')
    assert Settings(tmp_path / "s.json").folded_groups == [1, 2]


# ----- step 3: one video's own choices, reading its details, pacing -----

def _details():
    from app.engine.ytdlp import parse_video_info
    from tests.test_downloads_list import INFO
    return parse_video_info(INFO)


def test_a_video_can_have_its_own_type_and_quality():
    choice = choice_of("a", "b", "c")
    choice.set_mode(2, DownloadMode.AUDIO_ONLY)
    choice.set_cap(3, 480)
    made = {i.position: i for i in choice.items(
        "youtube", Path("/x"), DownloadMode.VIDEO_AUDIO, 1080, "original",
        ConnectionMode.DIRECT, False)}
    assert (made[1].mode, made[1].max_quality) == (DownloadMode.VIDEO_AUDIO, 1080)
    assert (made[2].mode, made[2].max_quality) == (DownloadMode.AUDIO_ONLY, None)
    assert (made[3].mode, made[3].max_quality) == (DownloadMode.VIDEO_AUDIO, 480)
    choice.set_cap(3, None)                    # back to "same as list"
    again = choice.items("youtube", Path("/x"), DownloadMode.VIDEO_AUDIO, 720,
                         "original", ConnectionMode.DIRECT, False)
    assert again[2].max_quality == 720


def test_best_available_means_no_limit_and_audio_uses_the_audio_default():
    from app.core.playlist_view import BEST
    choice = choice_of("a", "b")
    choice.set_cap(1, BEST)
    choice.set_mode(2, DownloadMode.AUDIO_ONLY)
    made = choice.items("youtube", Path("/x"), DownloadMode.VIDEO_AUDIO, 1080,
                        "mkv", ConnectionMode.DIRECT, False)
    assert made[0].max_quality is None and made[0].output == "mkv"
    assert made[1].output == "mp3"                 # an audio video: the default
    choice.set_output(2, "opus")
    again = choice.items("youtube", Path("/x"), DownloadMode.VIDEO_AUDIO, 1080,
                         "mkv", ConnectionMode.DIRECT, False)
    assert again[1].output == "opus"               # its own choice
    choice.set_output(2, "mp4")                    # doesn't suit its type
    assert choice.items("youtube", Path("/x"), DownloadMode.VIDEO_AUDIO, 1080,
                        "mkv", ConnectionMode.DIRECT, False)[1].output == "mp3"


def test_details_read_for_a_video_are_described_and_kept_with_the_item():
    choice = choice_of("a")
    info = _details()
    choice.set_details(1, info, read_at=123.0)
    text = choice.describe(1, DownloadMode.VIDEO_AUDIO, 1080)
    assert text.startswith("Qualities: 720p") and "about" in text
    item = choice.items("youtube", Path("/x"), DownloadMode.VIDEO_AUDIO, 1080,
                        False, ConnectionMode.DIRECT, False)[0]
    assert item.info is info and item.info_read_at == 123.0


def test_a_choice_the_video_does_not_offer_is_dropped_when_details_arrive():
    choice = choice_of("a")
    choice.set_mode(1, DownloadMode.AUDIO_ONLY)
    choice.set_cap(1, 2160)
    choice.set_details(1, _details())          # offers 720p only, video and audio
    assert choice.mode_of(1) is DownloadMode.AUDIO_ONLY   # audio is offered
    assert choice.cap_of(1) is None                       # 2160p is not


def test_details_read_in_a_playlist_are_used_at_the_videos_turn(world):
    from app.core.models import PlaylistItem
    info = _details()
    folder = world.folder / "L"
    item = items(folder, 2)
    item[0] = PlaylistItem(**{**item[0].__dict__, "info": info,
                              "info_read_at": world.now})
    world.manager.add_playlist(item)
    go(world, world.manager.next_job(nothing, nothing), "ok")
    assert not [c for c in world.site.runs if "--dump-single-json" in c]
    world.now += world.manager.gap_seconds
    go(world, world.manager.next_job(nothing, nothing), "ok")      # no details read
    assert [c for c in world.site.runs if "--dump-single-json" in c]


def test_details_older_than_an_hour_are_read_again(world):
    from app.core.models import PlaylistItem
    item = items(world.folder / "L", 1)
    item[0] = PlaylistItem(**{**item[0].__dict__, "info": _details(),
                              "info_read_at": world.now - 3601})
    world.manager.add_playlist(item)
    go(world, world.manager.next_job(nothing, nothing), "ok")
    assert [c for c in world.site.runs if "--dump-single-json" in c]


def test_reads_are_paced_one_at_a_time_with_a_wait_between():
    from app.core.read_queue import ReadQueue
    now = [100.0]
    queue = ReadQueue(lambda: now[0])
    queue.add(1)
    queue.add(2)
    assert queue.next_to_start(5) == 1            # the first starts at once
    assert queue.next_to_start(5) is None         # one at a time
    queue.finish()
    assert queue.seconds_left(5) == 5 and queue.next_to_start(5) is None
    now[0] += 3
    assert queue.seconds_left(5) == 2
    now[0] += 2
    assert queue.next_to_start(5) == 2
    queue.finish()
    queue.add(3)
    assert queue.cancel(3) and not queue.cancel(3)
    queue.add(4)
    assert queue.next_to_start(0) == 4            # wait switched off


def test_the_wait_before_reading_is_a_setting_that_starts_on(tmp_path):
    settings = Settings(tmp_path / "s.json")
    assert settings.details_wait is True
    settings.details_wait = False
    assert Settings(tmp_path / "s.json").details_wait is False


def test_a_clash_needs_the_same_format(world, tmp_path):
    from app.core.models import RecordState
    from app.core.naming import name_in_use
    from app.core.output import extension, same_format
    folder = world.folder / "L"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "one.mp4").write_bytes(b"x")
    assert name_in_use(folder, "one") and name_in_use(folder, "one", None)
    assert name_in_use(folder, "one", "mp4") and name_in_use(folder, "ONE", "MP4")
    assert not name_in_use(folder, "one", "mkv")
    assert extension("mkv") == "mkv" and extension("original") is None
    assert same_format("mp4", "mp4") and not same_format("mp4", "mkv")
    assert same_format("original", "mkv") and same_format(None, "mp3")

    world.manager.add_playlist([_one(folder, "mp4")])
    record = world.manager.records[0]
    record.state, record.file_path = RecordState.COMPLETE, folder / "one.mp4"
    link = f"{URL}&n=1"
    assert world.manager.video_status(link, folder, "mp4") == "done"
    assert world.manager.video_status(link, folder, "mkv") is None
    assert world.manager.video_status(link, folder, "original") == "done"
    assert world.manager.video_status(link, folder) == "done"


def test_the_same_video_in_another_format_may_wait_in_the_same_folder(world):
    folder = world.folder / "L"
    assert world.manager.add_playlist([_one(folder, "mp4")]) == (1, 0)
    assert world.manager.add_playlist([_one(folder, "mp4")]) == (0, 1)
    assert world.manager.add_playlist([_one(folder, "mkv")]) == (1, 0)
    assert world.manager.video_status(f"{URL}&n=1", folder, "mp4") == "list"
    assert world.manager.video_status(f"{URL}&n=1", folder, "opus") is None


def _one(folder, output):
    return PlaylistItem(
        source_id="youtube", url=f"{URL}&n=1", title="T1", name="one",
        folder=folder, mode=DownloadMode.VIDEO_AUDIO, max_quality=720,
        output=output, connection=ConnectionMode.DIRECT, playlist_id="p",
        playlist_title="My list", position=1, total=1)


def test_a_finished_file_counts_by_its_real_extension(world):
    from app.core.models import RecordState
    folder, other = world.folder / "L", world.folder / "M"
    other.mkdir(parents=True, exist_ok=True)
    # an old download (format unknown) whose file turned out to be .webm
    world.manager.add_playlist([_one(other, "original")])
    record = world.manager.records[0]
    file = other / "one.webm"
    file.write_bytes(b"x")
    record.state, record.file_path = RecordState.COMPLETE, file
    link = f"{URL}&n=1"
    assert world.manager.video_status(link, folder, "mkv") is None
    assert world.manager.video_status(link, folder, "webm") == "elsewhere"
    assert world.manager.video_status(link, folder, "original") == "elsewhere"


def test_the_details_line_names_the_format():
    from app.core.models import FormatInfo, VideoInfo
    from app.core.playlist_view import describe_details
    f = FormatInfo("1", "mp4", 1080, 30, True, False, 500, vcodec="avc1", acodec="none")
    a = FormatInfo("3", "m4a", None, None, False, True, 50, vcodec="none", acodec="mp4a")
    info = VideoInfo("i", "T", None, 10, "site", (f, a))
    assert describe_details(info, DownloadMode.VIDEO_AUDIO, 1080).endswith(
        "(1080p, video with audio)")
    assert describe_details(info, DownloadMode.VIDEO_AUDIO, 1080, "mp4").endswith(
        "video with audio, MP4)")


def test_clashing_videos_can_be_renamed_overwritten_or_skipped(world):
    from app.core.playlist_view import clashing, resolve_clashes
    folder = world.folder / "L"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "one.mp4").write_bytes(b"x")
    mp4 = _one(folder, "mp4")
    mkv = _one(folder, "mkv")                      # same name, another format
    other = PlaylistItem(**{**mp4.__dict__, "name": "two", "position": 2,
                            "url": f"{URL}&n=2"})
    items = [mp4, other]
    assert [i.position for i in clashing(items)] == [1]
    assert clashing([mkv]) == []
    assert [i.position for i in clashing([_one(folder, "original")])] == [1]
    assert resolve_clashes(items, "rename") == items
    assert [i.position for i in resolve_clashes(items, "skip")] == [2]
    over = resolve_clashes(items, "overwrite")
    assert [i.overwrite for i in over] == [True, False]
    world.manager.add_playlist(over)
    assert [r.request.overwrite for r in world.manager.records
            if r.playlist_pos == 1] == [True]


def test_the_quality_list_goes_down_to_144p():
    from app.core.playlist_view import QUALITIES
    assert QUALITIES[-2:] == (240, 144)
