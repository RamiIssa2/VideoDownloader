"""The Downloads list: history, the manager, combined progress, the name check
and stopping at "too many requests"."""

import json
import sqlite3
import time
from pathlib import Path

import pytest

from app.core.combine import ProgressCombiner
from app.core.manager import QUEUED, Activity, DownloadManager
from app.core.messages import error_text
from app.core.models import (
    ConnectionMode,
    DownloadMode,
    DownloadRequest,
    PendingDownload,
    Progress,
    RecordState,
    StreamPin,
)
from app.core.session import DownloadSession, State
from app.core.table_view import Action, Bar, build_row, finished_time, website
from app.engine.errors import EngineError, ErrorKind
from app.engine.process import ProcessResult, stream_process
from app.engine.ytdlp import (
    REQUIRED_TOOLS,
    YtDlpEngine,
    expected_name,
    parse_progress,
    partial_dir,
)
from app.infra.history import HistoryStore
from app.infra.pending import PendingStore
from app.infra.settings import Settings
from app.sites.registry import get_source

URL = "https://example.com/v?v=1"
INFO = json.dumps({"id": "1", "title": "Title", "formats": [
    {"format_id": "v", "filesize": 900, "height": 720, "vcodec": "avc1",
     "acodec": "none"},
    {"format_id": "a", "filesize": 100, "vcodec": "none", "acodec": "mp4a"},
]})
CHOSEN = ('CHOSENPARTS|[{"format_id": "v", "filesize": 900}, '
          '{"format_id": "a", "filesize": 100}]')


def nothing(*args):
    pass


class Site:
    """A fake yt-dlp. script: "ok", "exists", "stop", or an error line."""

    def __init__(self):
        self.script = []
        self.commands = []
        self.runs = []
        self.name_output = ""

    def run(self, command, timeout, stop=None):
        self.runs.append(command)
        if "--simulate" in command:
            return ProcessResult(0, self.name_output, "")
        return ProcessResult(0, INFO, "")

    def stream(self, command, on_line, idle_timeout, stop=None):
        self.commands.append(command)
        step = self.script.pop(0)
        paths = dict(a.split(":", 1) for a in command
                     if a.startswith(("home:", "temp:")))
        temp, home = Path(paths["temp"]), Path(paths["home"])
        name = command[command.index("--output") + 1].replace("%(ext)s", "mp4")
        on_line(CHOSEN)
        on_line("PROGRESS|450|900|NA|100|4|v|downloading")
        temp.mkdir(parents=True, exist_ok=True)
        if step == "exists":
            on_line(f"[download] {home / name} has already been downloaded")
            return 0
        if step == "ok":
            home.mkdir(parents=True, exist_ok=True)
            (home / name).write_bytes(b"x" * 1000)
            on_line(f"FINALPATH|{home / name}")
            return 0
        (temp / "part").write_text("data")
        if step == "stop":
            stop.set()
            from app.engine.process import ProcessStopped
            raise ProcessStopped
        on_line(step)
        return 1


class World:
    def __init__(self, tmp_path):
        tools = tmp_path / "tools"
        tools.mkdir()
        for name in REQUIRED_TOOLS:
            (tools / name).touch()
        self.site = Site()
        self.engine = YtDlpEngine(
            tools, self.site.run, self.site.stream, sleep=nothing)
        self.settings = Settings(tmp_path / "data" / "settings.json")
        self.database = tmp_path / "data" / "downloads.db"
        self.folder = tmp_path / "out"
        self.now = time.time()
        self.manager = self.open()

    def open(self, pending=None):
        manager = DownloadManager(
            self.engine, HistoryStore(self.database), self.settings)
        manager.load(pending)
        manager._clock = lambda: self.now  # tests move time by hand
        return manager

    def ready(self, url=URL, source="video_link"):
        rules = get_source(source)  # set up the way the app does it
        session = DownloadSession(
            self.engine, extra_args=rules.ytdlp_args, source_id=source,
            quick_server_retry=rules.server_retry_delays is None)
        session.finish(session.begin_fetch(url, ConnectionMode.DIRECT)())
        return session

    def add(self, *script, name="n", source="video_link", later=True, url=URL,
            mode=DownloadMode.VIDEO_AUDIO, folder=None):
        """later: enough time has passed since the last download, so the
        website's gap doesn't make this one wait."""
        if later:
            self.now += 31
        self.site.script = list(script)
        holder = []   # the download's id, known once it has started

        def progress(value):
            self.manager.on_progress(value, holder[0] if holder else None)

        def status(message):
            self.manager.on_status(message, holder[0] if holder else None)

        job = self.manager.add(
            self.ready(url, source=source), folder or self.folder, name, mode,
            720, False, progress, status)
        if hasattr(job, "record_id"):
            holder.append(job.record_id)
        return job

    def run(self, job):
        return self.manager.finish(job())


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr("app.engine.ytdlp.RETRY_DELAY_SECONDS", 0)
    return World(tmp_path)


NET = "ERROR: getaddrinfo failed"
SERVER = "ERROR: HTTP Error 503: Service Unavailable"


def test_a_finished_download_is_kept_with_its_file(world):
    record = world.run(world.add("ok")).record
    assert record.state is RecordState.COMPLETE
    assert record.file_path == world.folder / "n.mp4" and record.size == 1000
    assert world.manager.can_add and world.manager.active_id is None
    loaded = world.open().records
    assert [r.file_path for r in loaded] == [record.file_path]
    assert loaded[0].state is RecordState.COMPLETE and loaded[0].finished


def test_the_database_holds_no_media_addresses(world):
    world.run(world.add("ok"))
    row = sqlite3.connect(world.database).execute(
        "SELECT * FROM downloads").fetchone()
    assert "raw_json" not in str(row) and "googlevideo" not in str(row)


def test_progress_is_combined_and_survives_reopening(world):
    job = world.add("stop")
    manager = world.manager
    assert manager.running[manager.active_id].activity is Activity.STARTING
    record = world.run(job).record
    # 450 bytes of the 900-byte video, out of 1000 for video and audio.
    assert (record.downloaded, record.total, record.percent) == (450, 1000, 45.0)
    again = world.open()
    saved = again.records[0]
    assert saved.state is RecordState.UNFINISHED and saved.percent == 45.0
    assert saved.request.streams == (StreamPin("v", 900), StreamPin("a", 100))
    assert again.can_resume(saved.id)


def test_opening_the_list_requests_nothing(world):
    world.run(world.add("stop"))
    world.site.runs.clear()
    world.site.commands.clear()
    world.open()
    assert not world.site.runs and not world.site.commands


def test_a_download_cut_off_by_a_crash_comes_back_paused(world):
    world.add("ok")  # started, never finished
    again = world.open()
    assert again.active_id is None and again.can_resume(again.records[0].id)


def test_a_second_download_waits_its_turn(world):
    first = world.add("ok", name="one")
    assert world.add("ok", name="two") is QUEUED
    assert [r.request.name for r in world.manager.records] == ["two", "one"]
    assert world.manager.queue == [world.manager.records[0].id]


def test_resume_after_reopening_finishes(world):
    world.run(world.add("stop"))
    world.manager = world.open()
    record = world.manager.records[0]
    world.site.script = ["ok"]
    job = world.manager.resume(record.id, nothing, nothing)
    assert world.run(job).record.state is RecordState.COMPLETE


@pytest.mark.parametrize("while_running", [True, False])
def test_cancel_removes_the_row_and_partial_files(world, while_running):
    job = world.add("stop")
    record = world.manager.records[0]
    if while_running:
        assert world.manager.cancel(record.id) is None
        result = world.run(job)
    else:
        world.run(job)
        result = world.manager.cancel(record.id)
    assert result.removed and not result.cleanup_failed
    assert not world.manager.records and not world.open().records
    assert not partial_dir(record.request).exists()


def test_a_failure_is_shown_as_an_error_and_can_be_retried(world):
    record = world.run(world.add("ERROR: Video unavailable")).record
    assert (record.state, record.error_kind) == (RecordState.ERROR, "UNAVAILABLE")
    assert world.open().records[0].error_kind == "UNAVAILABLE"
    assert world.manager.can_resume(record.id)


def test_a_file_that_appears_is_kept_and_the_new_one_is_numbered(world):
    first = world.run(world.add("exists"))
    record = first.record
    assert first.renamed and record.request.name == "n (1)"
    assert record.renamed_from == "n" and world.manager.queue == [record.id]
    world.site.script = ["ok"]
    job = world.manager.next_job(nothing, nothing)  # no waiting: it was renamed
    done = world.run(job).record
    assert done.file_path.name == "n (1).mp4" and not done.request.overwrite


def test_overwrite_after_an_existing_file(world):
    record = world.run(world.add("exists")).record
    world.site.script = ["stop"]
    job = world.manager.start_again(record.id, nothing, nothing, overwrite=True)
    assert world.run(job).record.request.overwrite


def test_a_new_name_drops_an_earlier_overwrite(world):
    record = world.run(world.add("stop")).record
    for options, expected in (({"overwrite": True}, True), ({"name": "x"}, False)):
        world.site.script = ["stop"]
        job = world.manager.start_again(record.id, nothing, nothing, **options)
        assert world.run(job).record.request.overwrite is expected


def test_the_countdown_retries_and_waits_behind_questions(world):
    world.settings.auto_retry = True
    record = world.run(world.add(NET, NET)).record
    manager = world.manager
    assert manager.retry_waiting(record.id) and manager.retry.remaining == 15
    manager.holds = 1
    assert all(manager.tick(nothing, nothing) is None for _ in range(100))
    manager.holds = 0
    jobs = [manager.tick(nothing, nothing) for _ in range(15)]
    assert jobs[:14] == [None] * 14 and jobs[14] is not None
    world.site.script = [NET, NET]
    world.run(jobs[14])
    assert manager.retry.remaining == 30


def test_turning_the_setting_off_stops_the_countdown(world):
    world.settings.auto_retry = True
    record = world.run(world.add(NET, NET)).record
    world.settings.auto_retry = False
    assert world.manager.tick(nothing, nothing) is None
    assert not world.manager.retry_waiting(record.id)


def test_changing_connection_stops_the_countdown(world):
    world.settings.auto_retry = True
    record = world.run(world.add(NET, NET)).record
    assert world.manager.set_connection(record.id, ConnectionMode.SYSTEM_PROXY)
    assert not world.manager.retry.waiting
    assert world.open().records[0].request.connection is ConnectionMode.SYSTEM_PROXY


def test_youtube_server_errors_stay_careful(world):
    world.settings.auto_retry = True
    record = world.run(world.add(SERVER, source="youtube")).record
    assert len(world.site.commands) == 1  # no quick second attempt
    assert (world.manager.retry.remaining, world.manager.retry.limit) == (60, 2)
    assert "youtube:skip=hls" in record.request.extra_args


def test_closing_keeps_the_download_paused(world):
    job = world.add("stop")
    world.manager.request_stop_for_close()
    world.manager.close(job())
    assert world.open().records[0].state is RecordState.UNFINISHED
    assert world.manager.finish(None) is None  # a late signal does nothing


def test_the_earlier_unfinished_download_is_imported_once(world, tmp_path):
    pending = PendingStore(tmp_path / "data" / "pending.json")
    pending.save(PendingDownload("video_link", "Old", DownloadRequest(
        URL, world.folder, "old", streams=(StreamPin("v", 900),))))
    manager = world.open(pending)
    assert [r.title for r in manager.records] == ["Old"]
    assert pending.load() is None and manager.can_resume(manager.records[0].id)
    assert [r.title for r in world.open(pending).records] == ["Old"]


def test_history_off_keeps_finished_items_only_until_close(world):
    world.settings.keep_history = False
    world.run(world.add("ok"))
    assert len(world.manager.records) == 1 and not world.open().records


def test_unfinished_items_are_saved_even_with_history_off(world):
    world.settings.keep_history = False
    world.run(world.add("stop"))
    assert len(world.open().records) == 1


@pytest.mark.parametrize("remove, left", [(True, 0), (False, 1)])
def test_turning_history_off_asks_about_existing_entries(world, remove, left):
    world.run(world.add("ok"))
    world.manager.set_keep_history(False, remove_existing=remove)
    assert len(world.open().records) == left


def test_turning_history_on_saves_what_is_shown(world):
    world.settings.keep_history = False
    world.run(world.add("ok"))
    world.manager.set_keep_history(True)
    assert len(world.open().records) == 1


def test_remove_and_clear_keep_the_files(world):
    first = world.run(world.add("ok", name="one")).record
    second = world.run(world.add("ok", name="two")).record
    world.manager.remove(first.id)
    world.run(world.add("stop", name="three"))
    world.manager.clear_history()
    assert [r.request.name for r in world.manager.records] == ["three"]
    assert first.file_path.exists() and second.file_path.exists()


def test_delete_file_uses_the_recycle_bin_function(world):
    record = world.run(world.add("ok")).record
    moved = []

    def trash(path):
        moved.append(path)
        path.unlink()

    assert world.manager.delete_file(record.id, trash)
    assert moved == [record.file_path] and not world.manager.records


def test_a_file_that_cannot_be_moved_stays_listed(world):
    record = world.run(world.add("ok")).record

    def broken(path):
        raise OSError("in use")

    assert not world.manager.delete_file(record.id, broken)
    assert not world.manager.delete_file(record.id, nothing)
    assert world.manager.records and record.file_path.exists()


def test_a_missing_file_is_noticed(world):
    record = world.run(world.add("ok")).record
    assert not world.manager.file_missing(record)
    record.file_path.unlink()
    assert world.manager.file_missing(record)


def test_a_damaged_database_is_set_aside(tmp_path):
    path = tmp_path / "downloads.db"
    path.write_bytes(b"this is not a database" * 50)
    assert HistoryStore(path).load() == []
    assert (tmp_path / "downloads.db.damaged").exists()


def test_one_bad_row_does_not_hide_the_others(world):
    world.run(world.add("ok", name="one"))
    world.run(world.add("ok", name="two"))
    with sqlite3.connect(world.database) as db:
        db.execute("UPDATE downloads SET mode = 'NOPE' WHERE name = 'one'")
    assert [r.request.name for r in world.open().records] == ["two"]


# ----- combined progress -----

def progress(part, done, total, speed=10.0, **extra):
    return Progress(done, total, speed, None, part_id=part, **extra)


def test_two_streams_count_as_one_download():
    combiner = ProgressCombiner([("v", 900), ("a", 100)])
    first = combiner.combine(progress("v", 450, 900))
    assert (first.downloaded_bytes, first.total_bytes) == (450, 1000)
    assert first.total_is_estimate and first.eta_seconds == 55
    combiner.combine(progress("v", None, 900, finished=True))
    second = combiner.combine(progress("a", 50, 100))
    assert (second.downloaded_bytes, second.total_bytes) == (950, 1000)
    assert not second.total_is_estimate and second.percent == 95.0


def test_an_unknown_part_means_no_total_and_no_percent():
    combiner = ProgressCombiner([("v", None), ("a", None)])
    result = combiner.combine(progress("v", 450, 900))
    assert (result.downloaded_bytes, result.total_bytes) == (450, None)
    assert result.percent is None and result.eta_seconds is None


def test_unrecognised_progress_passes_through():
    combiner = ProgressCombiner([("v", 900)])
    other = progress(None, 1, 2)
    assert combiner.combine(other) is other


def test_progress_lines_name_their_stream():
    line = "PROGRESS|NA|900|NA|NA|NA|v|finished"
    result = parse_progress(line)
    assert (result.part_id, result.finished) == ("v", True)
    assert parse_progress("PROGRESS|1|2|NA|3|4").part_id is None


# ----- file name check -----

def name_line(filename, ext="mp4", acodec="none"):
    return "NAMECHECK|" + json.dumps(
        {"filename": filename, "ext": ext, "acodec": acodec})


@pytest.mark.parametrize("mode, ext, acodec, expected", [
    (DownloadMode.VIDEO_AUDIO, "mp4", "mp4a", "n.mp4"),
    (DownloadMode.AUDIO_ONLY, "m4a", "mp4a.40.2", "n.m4a"),
    (DownloadMode.AUDIO_ONLY, "webm", "opus", "n.opus"),
    (DownloadMode.AUDIO_ONLY, "mp4", "mp4a.40.2", "n.m4a"),
    (DownloadMode.AUDIO_ONLY, "webm", "vorbis", "n.ogg"),
    (DownloadMode.AUDIO_ONLY, "webm", "something", None),
])
def test_expected_file_name(mode, ext, acodec, expected):
    name = "n.m4a" if ext == "m4a" else f"n.{ext}"
    output = name_line("C:\\Videos\\" + name, ext, acodec)
    assert expected_name(output, mode) == expected


def test_the_name_check_cannot_download_or_reach_a_website(world):
    world.folder.mkdir()
    (world.folder / "n.mp4").write_text("old")
    world.site.name_output = name_line(str(world.folder / "n.mp4"))
    session = world.ready()
    world.site.runs.clear()
    outcome = session.begin_check(world.folder, "n")()
    assert outcome.existing == world.folder / "n.mp4"
    command = world.site.runs[0]
    assert len(world.site.runs) == 1 and not world.site.commands
    assert "--simulate" in command and "--no-simulate" not in command
    assert command.count("--proxy=http://127.0.0.1:9") == 1
    assert "--proxy=" not in command and URL not in command
    assert "--load-info-json" in command
    session.finish(outcome)
    assert session.state is State.READY


def test_no_clash_or_a_failed_check_lets_the_download_continue(world):
    world.folder.mkdir()
    session = world.ready()
    for output in (name_line(str(world.folder / "new.mp4")), "nonsense", ""):
        world.site.name_output = output
        outcome = session.begin_check(world.folder, "n")()
        assert outcome.existing is None
        session.finish(outcome)


# ----- too many requests -----

@pytest.mark.parametrize("line", [
    "[download] Got error: HTTP Error 429: Too Many Requests. "
    "Retrying fragment 1 (1/5)...",
    "WARNING: [youtube] HTTP Error 429: Too Many Requests. Retrying (1/1)...",
    "ERROR: unable to download video data: HTTP Error 429: Too Many Requests",
])
def test_too_many_requests_stops_yt_dlp_at_once(world, line):
    world.settings.auto_retry = True
    seen = []

    def stream(command, on_line, idle_timeout, stop=None):
        seen.append("started")
        on_line(line)
        seen.append("kept running")
        return 1

    world.engine._streamer = stream
    record = world.run(world.add()).record
    assert seen == ["started"] and record.error_kind == "RATE_LIMITED"
    assert world.manager.can_resume(record.id) and not world.manager.retry.waiting


def test_a_title_mentioning_429_stops_nothing(world):
    def stream(command, on_line, idle_timeout, stop=None):
        on_line("[download] Destination: Too Many Requests (HTTP Error 429).mp4")
        path = world.folder / "n.mp4"
        path.parent.mkdir(exist_ok=True)
        path.write_text("x")
        on_line(f"FINALPATH|{path}")
        return 0

    world.engine._streamer = stream
    assert world.run(world.add()).record.state is RecordState.COMPLETE


def test_a_real_process_is_stopped_at_too_many_requests(tmp_path):
    """The real streaming code ends the program as soon as the line arrives."""
    import sys
    marker = tmp_path / "survived"
    script = ("import time; print('[download] Got error: HTTP Error 429', "
              "flush=True); time.sleep(4); open(r'%s', 'w').close()" % marker)

    def on_line(line):
        raise EngineError(ErrorKind.RATE_LIMITED, line)

    with pytest.raises(EngineError):
        stream_process([sys.executable, "-c", script], on_line, 30)
    assert not marker.exists()


def test_messages_keep_advice_behind_see_more():
    short, more = error_text(ErrorKind.NETWORK, "", ConnectionMode.SYSTEM_PROXY)
    assert short == ErrorKind.NETWORK.value and "your own IP address" in more
    assert "VPN" not in error_text(
        ErrorKind.NETWORK, "", ConnectionMode.DIRECT)[1]
    assert "hour" in error_text(
        ErrorKind.RATE_LIMITED, "", ConnectionMode.DIRECT)[1]


# ----- what the table shows -----

def row_of(world, record):
    return build_row(record, world.manager, world.manager.file_missing(record))


def test_rows_for_each_stage_of_a_download(world):
    job = world.add("stop")
    record = world.manager.records[0]
    row = row_of(world, record)
    assert (row.first, row.second, row.status, row.bar) == (
        Action.CANCEL, Action.PAUSE, "Starting", Bar.BUSY)

    world.manager.on_progress(Progress(450, 1000, 2_097_152.0, 65, True))
    row = row_of(world, record)
    assert (row.status, row.bar, row.percent) == ("", Bar.ACTIVE, "45%")
    assert (row.speed, row.time) == ("2.0 MiB/s", "1:05") and "~" in row.size

    world.manager.on_status("Combining video and audio...")
    row = row_of(world, record)
    assert (row.status, row.bar, row.speed) == ("Combining/Saving", Bar.BUSY, "—")

    world.manager.pause(record.id)
    row = row_of(world, record)
    assert row.status == "Pausing" and not row.second_enabled

    world.run(job)
    row = row_of(world, record)
    assert (row.second, row.status, row.bar) == (
        Action.RESUME, "Paused", Bar.PAUSED)
    assert (row.speed, row.time, row.can_open) == ("—", "—", None)
    assert "IP address" in row.second_hint  # this one uses Direct


def test_rows_for_errors_and_countdowns(world):
    record = world.run(world.add("ERROR: Video unavailable")).record
    row = row_of(world, record)
    assert (row.second, row.status, row.is_error) == (Action.RETRY, "Error", True)
    assert row.percent != "—"  # the saved progress stays visible
    world.manager.cancel(record.id)

    world.settings.auto_retry = True
    record = world.run(world.add(NET, NET)).record
    row = row_of(world, record)
    assert (row.second, row.status, row.bar, row.is_error) == (
        Action.RETRY, "Retrying in 15 s", Bar.PAUSED, False)


def test_rows_for_finished_and_missing_files(world):
    record = world.run(world.add("ok")).record
    row = row_of(world, record)
    assert (row.first, row.second, row.status) == (
        Action.DELETE, Action.FOLDER, "Complete")
    assert row.can_open and row.second_enabled and row.time != "—"
    assert (row.name, row.speed, row.percent) == ("n", "—", "—")
    record.file_path.unlink()
    row = row_of(world, record)
    assert row.status == "File not found" and row.can_open is False


def test_website_badges_come_from_the_link_alone():
    assert website("https://youtu.be/abc") == ("youtube", "YouTube")
    assert website("https://www.example.com/v") == ("web", "example.com")
    assert website("https://notyoutube.com/v")[0] == "web"


def test_finish_dates_show_the_year_only_when_it_differs():
    then = time.mktime((2026, 11, 30, 16, 8, 0, 0, 0, -1))
    assert finished_time(then, then) == "30 Nov, 16:08"
    later = time.mktime((2027, 1, 2, 9, 0, 0, 0, 0, -1))
    assert finished_time(then, later) == "30 Nov 2026, 16:08"


def test_a_download_keeps_its_id_if_saving_fails_then_recovers(world, monkeypatch):
    real = sqlite3.connect

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("disk is full")

    monkeypatch.setattr("app.infra.history.sqlite3.connect", broken)
    job = world.add("stop")
    record = world.manager.records[0]
    given = record.id
    monkeypatch.setattr("app.infra.history.sqlite3.connect", real)
    assert world.run(job).record.id == given
    assert world.manager.can_resume(given)
