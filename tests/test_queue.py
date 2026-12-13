"""The queue: order, the gap between downloads, Pause queue, holds, duplicates."""

import sqlite3

import pytest

from app.core.formatting import elide_text
from app.core.manager import GAP_SECONDS, QUEUED, WHOLE_QUEUE
from app.core.messages import ago_text, hold_text
from app.core.models import DownloadMode, RecordState
from app.core.table_view import Action, build_row
from app.engine.errors import ErrorKind
from app.infra.history import HistoryStore
from tests.test_downloads_list import NET, URL, World, nothing  # noqa: F401
from tests.test_downloads_list import world  # noqa: F401  (the fixture)

OTHER = "https://other.example.org/v?v=2"
THIRD = "https://third.example.net/v?v=3"
LIMITED = "ERROR: HTTP Error 429: Too Many Requests"
SIGN_IN = "ERROR: Sign in to confirm you're not a bot"
ODD = "ERROR: something nobody expected"


def go(world, job, *script):
    """Run a started download, with the fake website following this script."""
    world.site.script = list(script)
    return world.manager.finish(job())


def names(world):
    return [world.manager.get(i).request.name for i in world.manager.queue]


def next_job(world):
    return world.manager.next_job(nothing, nothing)


def row(world, record):
    return build_row(record, world.manager, False)


def test_waiting_downloads_start_in_the_order_they_joined(world):
    first = world.add("stop", name="one", url=URL)
    assert world.add("ok", name="two", url=OTHER) is QUEUED
    assert world.add("ok", name="three", url=THIRD) is QUEUED
    assert names(world) == ["two", "three"]
    go(world, first, "stop")
    assert go(world, next_job(world), "ok").record.request.name == "two"
    assert names(world) == ["three"]


def test_a_new_download_starts_at_once_when_nothing_waits(world):
    assert callable(world.add("ok", name="one"))
    assert not world.manager.queue and world.manager.active_id is not None


def test_the_same_website_waits_a_gap_and_another_one_does_not(world):
    first = world.add("ok", name="one", url=URL)
    go(world, first, "ok")
    # Right after: the same website waits, another website starts at once.
    assert world.add("ok", name="same", url=URL, later=False) is QUEUED
    record = world.manager.get(world.manager.queue[0])
    assert row(world, record).status == f"Waiting {GAP_SECONDS} s"
    assert next_job(world) is None
    world.now += GAP_SECONDS - 5
    assert row(world, record).status == "Waiting 5 s" and next_job(world) is None
    world.now += 5
    assert row(world, record).status == "Waiting"
    assert next_job(world) is not None


def test_another_website_does_not_wait(world):
    go(world, world.add("ok", name="one", url=URL), "ok")
    job = world.add("ok", name="other", url=OTHER, later=False)
    assert callable(job)


def test_the_gap_also_follows_a_pause(world):
    first = world.add("stop", name="one", url=URL)
    world.manager.pause(world.manager.active_id)
    go(world, first, "stop")
    assert world.add("ok", name="two", url=URL, later=False) is QUEUED
    assert next_job(world) is None


def test_resuming_while_busy_goes_next_in_line_in_the_order_pressed(world):
    go(world, world.add("stop", name="one", url=URL), "stop")
    go(world, world.add("stop", name="two", url=OTHER), "stop")
    world.add("stop", name="run", url=THIRD)
    assert world.add("ok", name="late", url=URL, later=False) is QUEUED
    ids = {r.request.name: r.id for r in world.manager.records}
    assert world.manager.resume(ids["two"], nothing, nothing) is QUEUED
    assert world.manager.resume(ids["one"], nothing, nothing) is QUEUED
    assert names(world) == ["two", "one", "late"]
    row_ = row(world, world.manager.get(ids["one"]))
    assert (row_.second, row_.status) == (Action.PAUSE, "Waiting")


def test_pause_takes_a_waiting_download_out_of_the_queue(world):
    world.add("stop", name="one", url=URL)
    world.add("ok", name="two", url=OTHER)
    record = world.manager.get(world.manager.queue[0])
    world.manager.pause(record.id)
    assert not world.manager.queue
    assert row(world, record).status == "Paused"
    assert world.manager.queue_active  # the first one still runs


def test_cancelling_a_waiting_download_removes_it(world):
    world.add("stop", name="one", url=URL)
    world.add("ok", name="two", url=OTHER)
    record = world.manager.get(world.manager.queue[0])
    result = world.manager.cancel(record.id)
    assert result.removed and not world.manager.queue
    assert [r.request.name for r in world.manager.records] == ["one"]


def test_pause_queue_pauses_the_running_one_and_starts_nothing(world):
    running = world.add("stop", name="one", url=URL)
    world.add("ok", name="two", url=OTHER)
    manager = world.manager
    manager.pause_queue()
    go(world, running, "stop")
    assert names(world) == ["one", "two"] and manager.queue_paused
    assert next_job(world) is None
    manager.resume_queue()
    # Paused by the person: no wait afterwards, the paused one is first.
    assert go(world, next_job(world), "ok").record.request.name == "one"
    assert go(world, next_job(world), "ok").record.request.name == "two"


def test_resume_on_a_row_runs_only_that_one_while_the_queue_is_paused(world):
    go(world, world.add("stop", name="one", url=URL), "stop")
    manager = world.manager
    manager.pause_queue()
    world.add("ok", name="two", url=OTHER)
    first = next(r for r in manager.records if r.request.name == "one")
    world.site.script = ["stop"]
    job = manager.resume(first.id, nothing, nothing)
    assert callable(job) and manager.active_id == first.id
    assert manager.queue_paused and len(manager.queue) == 1


def test_individually_paused_downloads_stay_paused_after_resume_queue(world):
    one = world.add("stop", name="one", url=URL)
    world.manager.pause(world.manager.active_id)
    go(world, one, "stop")
    world.manager.pause_queue()
    world.manager.resume_queue()
    assert next_job(world) is None  # "one" was paused by hand, not queued


def test_the_queue_survives_reopening_and_stays_paused(world):
    first = world.add("stop", name="one", url=URL)
    world.add("ok", name="two", url=OTHER)
    world.add("ok", name="three", url=THIRD)
    go(world, first, "stop")
    again = world.open()
    assert [again.get(i).request.name for i in again.queue] == ["two", "three"]
    assert again.queue_paused
    assert again.next_job(nothing, nothing) is None
    again.resume_queue()
    world.site.script = ["ok"]
    assert again.next_job(nothing, nothing) is not None


def test_an_old_list_gets_the_new_columns(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE downloads (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                   "source_id TEXT, title TEXT, url TEXT, folder TEXT, name TEXT, "
                   "mode TEXT, max_quality INTEGER, connection TEXT, overwrite "
                   "INTEGER, streams TEXT, state TEXT, error_kind TEXT, "
                   "error_detail TEXT, file_path TEXT, downloaded INTEGER, total "
                   "INTEGER, total_is_estimate INTEGER, size INTEGER, created REAL, "
                   "finished REAL)")
        db.execute("INSERT INTO downloads (source_id, title, url, folder, name, "
                   "mode, connection, overwrite, streams, state, created) VALUES "
                   "('video_link','T','https://example.com/v','C:/x','n',"
                   "'VIDEO_AUDIO','DIRECT',0,'[]','UNFINISHED',1)")
    records = HistoryStore(path).load()
    assert len(records) == 1 and records[0].queue_pos == 0
    assert records[0].renamed_from is None


# ----- holds -----

def test_a_network_error_holds_the_whole_queue(world):
    failing = world.add(NET, NET, name="one", url=URL)
    world.add("ok", name="two", url=OTHER)
    go(world, failing, NET, NET)
    manager = world.manager
    (hold,) = manager.active_holds()
    assert hold.scope == WHOLE_QUEUE and hold.kind is ErrorKind.NETWORK
    waiting = manager.get(manager.queue[0])
    assert row(world, waiting).status == "On hold"
    assert next_job(world) is None
    # Retry now (a normal resume) tries that one; success lifts the hold.
    go(world, manager.resume(hold.record_id, nothing, nothing), "ok")
    assert not manager.active_holds()
    assert next_job(world) is not None


def test_too_many_requests_holds_only_that_website(world):
    failing = world.add(LIMITED, name="one", url=URL)
    world.add("ok", name="same", url=URL)
    world.add("ok", name="other", url=OTHER)
    go(world, failing, LIMITED)
    manager = world.manager
    (hold,) = manager.active_holds()
    assert hold.scope == "web" or hold.scope.endswith("example.com")
    assert hold.needs_confirmation(world.now)
    assert not hold.needs_confirmation(world.now + 3601)
    world.now += GAP_SECONDS + 1
    assert go(world, next_job(world), "ok").record.request.name == "other"
    assert names(world) == ["same"]
    assert next_job(world) is None  # that website stays on hold


def test_sign_in_holds_that_website_and_survives_reopening(world):
    world.run(world.add(SIGN_IN, name="one", url=URL))
    again = world.open()
    (hold,) = again.active_holds()
    assert hold.kind is ErrorKind.SIGN_IN_REQUIRED and hold.since is None
    assert hold.needs_confirmation(world.now) is False


def test_one_unrecognised_error_holds_nothing_but_two_hold_that_website(world):
    world.run(world.add(ODD, name="one", url=URL))
    assert not world.manager.active_holds()
    world.run(world.add(ODD, name="two", url=URL))
    (hold,) = world.manager.active_holds()
    assert hold.kind is ErrorKind.UNKNOWN


def test_errors_about_one_video_hold_nothing(world):
    world.run(world.add("ERROR: Video unavailable", name="one", url=URL))
    assert not world.manager.active_holds()


def test_hold_texts_give_a_next_step():
    for kind in (ErrorKind.NETWORK, ErrorKind.RATE_LIMITED,
                 ErrorKind.SIGN_IN_REQUIRED, ErrorKind.UNKNOWN,
                 ErrorKind.FILE_PROBLEM):
        short, details = hold_text(kind, "Example")
        assert short and "Retry now" in details
    assert "hour" in hold_text(ErrorKind.RATE_LIMITED, "Example")[1]
    assert ago_text(125) == "Error 2 min ago" and "earlier" in ago_text(None)


# ----- duplicates, names and numbering -----

def test_a_duplicate_is_found_by_link_type_quality_and_folder(world, tmp_path):
    world.run(world.add("stop", name="one", url=URL))
    manager = world.manager
    mode = DownloadMode.VIDEO_AUDIO
    assert manager.find_duplicate(URL, mode, 720, world.folder) is not None
    assert manager.find_duplicate(URL, mode, 480, world.folder) is None
    assert manager.find_duplicate(URL, DownloadMode.AUDIO_ONLY, 720, world.folder) is None
    assert manager.find_duplicate(URL, mode, 720, tmp_path / "elsewhere") is None
    assert manager.find_duplicate(OTHER, mode, 720, world.folder) is None


def test_audio_ignores_the_quality_when_looking_for_duplicates(world):
    world.run(world.add("stop", name="one", url=URL, mode=DownloadMode.AUDIO_ONLY))
    assert world.manager.find_duplicate(
        URL, DownloadMode.AUDIO_ONLY, 480, world.folder) is not None


def test_finished_downloads_are_not_duplicates(world):
    world.run(world.add("ok", name="one", url=URL))
    assert world.manager.find_duplicate(
        URL, DownloadMode.VIDEO_AUDIO, 720, world.folder) is None


def test_a_name_used_by_another_waiting_download_is_taken(world):
    world.run(world.add("stop", name="Holiday", url=URL))
    manager = world.manager
    assert manager.name_taken(world.folder, "holiday")
    assert not manager.name_taken(world.folder, "Other")


def test_free_names_skip_files_and_waiting_downloads(world):
    world.folder.mkdir()
    (world.folder / "Holiday.mp4").write_text("x")
    (world.folder / "Holiday (1).webm").write_text("x")
    world.run(world.add("stop", name="Holiday (2)", url=URL))
    assert world.manager.free_name(world.folder, "Holiday") == "Holiday (3)"
    assert world.manager.free_name(world.folder, "Holiday (1)") == "Holiday (3)"
    assert world.manager.free_name(world.folder, "Fresh") == "Fresh (1)"


def test_start_again_while_busy_waits_next_in_line(world):
    failed = world.run(world.add("ERROR: Video unavailable", name="one", url=URL))
    world.add("stop", name="running", url=OTHER)  # busy now
    assert world.manager.start_again(
        failed.record.id, nothing, nothing, name="new") is QUEUED
    record = failed.record
    assert record.request.name == "new" and record.state is RecordState.UNFINISHED
    assert world.manager.queue == [record.id]


# ----- the name cell -----

def test_long_names_are_cut_with_dots():
    assert elide_text("short", 20, len) == "short"
    cut = elide_text("A very long video name that does not fit", 20, len)
    assert cut.endswith("...") and len(cut) <= 20 and cut.startswith("A very long")
    assert elide_text("abcdefghij", 2, len) == "..."


def test_a_waiting_download_reads_its_details_before_it_starts(world):
    """So that its size and percentage are known from the start."""
    first = world.add("stop", name="one", url=URL)
    world.add("ok", name="two", url=OTHER)
    go(world, first, "stop")
    world.site.commands.clear()
    job = next_job(world)
    assert go(world, job, "ok").record.request.name == "two"
    assert any("--load-info-json" in " ".join(map(str, c)) for c in world.site.commands)


def test_a_download_waiting_out_the_gap_can_start_now(world):
    go(world, world.add("ok", name="one", url=URL), "ok")
    assert world.add("ok", name="same", url=URL, later=False) is QUEUED
    record = world.manager.get(world.manager.queue[0])
    assert row(world, record).second is Action.START
    assert "skips the rest" in row(world, record).second_hint
    job = world.manager.start_now(record.id, nothing, nothing)
    assert callable(job) and not world.manager.queue
    assert world.manager.active_id == record.id


def test_start_now_is_offered_only_for_the_gap(world):
    first = world.add("stop", name="one", url=URL)
    assert world.add("ok", name="behind", url=URL, later=False) is QUEUED
    behind = world.manager.get(world.manager.queue[0])
    # Another download is running: only one runs at a time.
    assert row(world, behind).second is Action.PAUSE
    assert world.manager.start_now(behind.id, nothing, nothing) is None
    go(world, first, "ok")
    assert row(world, behind).second is Action.START  # now only the gap is left


def test_start_now_is_not_offered_while_the_queue_is_held(world):
    go(world, world.add("ok", name="one", url=URL), "ok")
    world.add("ok", name="same", url=URL, later=False)
    record = world.manager.get(world.manager.queue[0])
    world.manager.pause_queue()
    assert row(world, record).second is Action.RESUME and row(world, record).status == "Paused"
    assert not world.manager.can_start_now(record.id)
