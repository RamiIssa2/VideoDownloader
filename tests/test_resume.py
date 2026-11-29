"""Saved downloads, resuming with the same streams, and automatic retries."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from app.core.models import (
    ConnectionMode,
    DownloadMode,
    DownloadRequest,
    PendingDownload,
    StreamPin,
)
from app.core.retry import RETRY_DELAYS, AutoRetry
from app.core.session import DownloadSession, State
from app.engine.errors import EngineError, ErrorKind, classify_download
from app.engine.process import ProcessResult
from app.engine.ytdlp import (
    REQUIRED_TOOLS,
    YtDlpEngine,
    check_streams,
    parse_streams,
    partial_dir,
)
from app.infra.pending import PendingStore
from app.infra.settings import Settings

URL = "https://example.com/v?v=1"
MERGED = ('CHOSENPARTS|[{"format_id": "137", "filesize": 100}, '
          '{"format_id": "140", "filesize": 10}]')
WHOLE = 'CHOSEN|{"format_id": "137+140"}'
PINS = (StreamPin("137", 100), StreamPin("140", 10))
OK, NET = 0, 1


def details(*formats):
    return json.dumps({"id": "1", "title": "Title", "formats": list(formats)})


SAME = details({"format_id": "137", "filesize": 100, "vcodec": "vp9"},
               {"format_id": "140", "filesize": 10, "vcodec": "none"})


class Site:
    """Fake yt-dlp. `info` is what the website offers right now."""

    def __init__(self):
        self.info = SAME
        self.info_commands = []
        self.commands = []
        self.script = []

    def run(self, command, timeout, stop=None):
        self.info_commands.append(command)
        return ProcessResult(0, self.info, "")

    def stream(self, command, on_line, idle_timeout, stop=None):
        self.commands.append(command)
        outcome = self.script.pop(0)
        temp = Path(next(a for a in command if a.startswith("temp:"))[5:])
        on_line(MERGED)
        on_line(WHOLE)
        temp.mkdir(parents=True, exist_ok=True)
        part = temp / "n.f137.mp4.part"
        if outcome == NET:
            part.write_text("data")
            on_line("ERROR: getaddrinfo failed")
            return 1
        part.unlink(missing_ok=True)
        on_line(f"FINALPATH|{temp.parent.parent / 'n.mp4'}")
        return 0


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr("app.engine.ytdlp.RETRY_DELAY_SECONDS", 0)
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in REQUIRED_TOOLS:
        (tools / name).touch()
    site = Site()
    engine = YtDlpEngine(tools, site.run, site.stream, sleep=lambda s: None)
    store = PendingStore(tmp_path / "data" / "pending.json")
    return engine, site, store, tmp_path / "out"


def new_session(engine, store):
    return DownloadSession(engine, store=store, source_id="video_link")


def interrupted(world, connection=ConnectionMode.SYSTEM_PROXY):
    """A download that failed twice with a network error and is now paused."""
    engine, site, store, folder = world
    session = new_session(engine, store)
    session.finish(session.begin_fetch(URL, connection)())
    site.script = [NET, NET]
    report = session.finish(session.begin_download(
        folder, "n", lambda p: None, lambda m: None)())
    assert report.outcome.error.kind is ErrorKind.NETWORK
    assert session.state is State.PAUSED
    return session


def run(session, method="begin_resume", **options):
    job = getattr(session, method)(lambda p: None, lambda m: None, **options)
    return session.finish(job())


def option(command, name):
    return command[command.index(name) + 1]


def test_chosen_streams_are_read():
    assert parse_streams(MERGED.split("|", 1)[1]) == PINS
    assert parse_streams('{"format_id": "18"}') == (StreamPin("18"),)
    for nothing in ("NA", "[]", "{}", "5"):
        assert parse_streams(nothing) == ()


def test_download_command_reports_streams_without_addresses(world, tmp_path):
    command = world[0].build_download_command(DownloadRequest(URL, tmp_path))
    printed = [command[i + 1] for i, a in enumerate(command) if a == "--print"]
    assert [p for p in printed if p.startswith("before_dl:")] == [
        "before_dl:CHOSENPARTS|%(requested_formats.:.{format_id,filesize})j",
        "before_dl:CHOSEN|%(.{format_id,filesize})j"]


@pytest.mark.parametrize("info", [
    details({"format_id": "137", "filesize": 100}),                # one missing
    details({"format_id": "137", "filesize": 101},                 # size changed
            {"format_id": "140", "filesize": 10})])
def test_changed_streams_cannot_be_resumed(info):
    with pytest.raises(EngineError) as error:
        check_streams(info, PINS)
    assert error.value.kind is ErrorKind.CANT_RESUME


def test_unreported_size_is_not_a_change():
    check_streams(details({"format_id": "137"}, {"format_id": "140"}), PINS)


def test_the_internal_retry_checks_and_pins_the_same_streams(world):
    interrupted(world)
    _, site, _, _ = world
    first, second = site.commands
    assert option(first, "--format") == "bv*+ba/b"
    assert option(second, "--format") == "137+140"
    assert len(site.info_commands) == 2  # Get details, then the retry's check


def test_unfinished_download_is_saved_without_media_addresses(world):
    session = interrupted(world)
    saved = world[2].load()
    assert saved.title == "Title" and saved.source_id == "video_link"
    assert saved.request.streams == PINS
    assert saved.request.folder == session.request.folder
    assert "raw_json" not in (world[2]._path.read_text())


def test_restored_download_waits_then_resumes_the_same_streams(world):
    interrupted(world, ConnectionMode.DIRECT)
    engine, site, store, _ = world
    site.commands.clear()
    site.info_commands.clear()
    session = new_session(engine, store)       # the app was reopened
    session.restore(store.load())
    assert session.state is State.PAUSED
    assert session.request.connection is ConnectionMode.DIRECT
    assert not site.commands and not site.info_commands  # no requests yet
    site.script = [OK]
    run(session)
    assert option(site.commands[0], "--format") == "137+140"
    assert "--proxy=" in site.commands[0]
    assert len(site.info_commands) == 1
    assert store.load() is None and session.state is State.IDLE


def test_changed_stream_stops_before_any_data_and_keeps_partials(world):
    session = interrupted(world)
    _, site, store, _ = world
    site.commands.clear()
    site.info = details({"format_id": "999"})
    report = run(session)
    assert report.outcome.error.kind is ErrorKind.CANT_RESUME
    assert not site.commands              # yt-dlp never started downloading
    assert session.state is State.PAUSED and store.load() is not None
    assert partial_dir(session.request).exists()


def test_start_again_deletes_partials_and_chooses_new_streams(world):
    session = interrupted(world)
    _, site, store, _ = world
    leftover = partial_dir(session.request) / "old.part"
    leftover.write_text("old")
    site.script = [OK]
    run(session, "begin_again")
    assert not leftover.exists()
    assert option(site.commands[-1], "--format") == "bv*+ba/b"
    assert store.load() is None


def test_start_again_does_nothing_if_partials_cannot_be_deleted(world):
    session = interrupted(world)
    session._engine.discard_partial = lambda request: False
    assert session.begin_again(lambda p: None, lambda m: None) is None
    assert session.state is State.PAUSED and session.request.streams == PINS


def test_partial_files_without_stream_record_are_not_resumed(world):
    session = interrupted(world)
    session.request = replace(session.request, streams=())
    assert run(session).outcome.error.kind is ErrorKind.CANT_RESUME


def test_changing_connection_while_paused(world):
    session = interrupted(world)
    _, site, store, _ = world
    session.set_connection(ConnectionMode.DIRECT)
    assert store.load().request.connection is ConnectionMode.DIRECT
    site.script = [OK]
    run(session)
    assert "--proxy=" in site.commands[-1]
    assert "--proxy=" in site.info_commands[-1]


def test_details_from_the_old_connection_are_never_used_after_a_change(world):
    session = interrupted(world)
    session.set_connection(ConnectionMode.DIRECT)
    session.cancel()
    assert session.state is State.IDLE and session.info is None
    with pytest.raises(RuntimeError):
        session.begin_download(world[3], "n", lambda p: None, lambda m: None)


def test_cancel_forgets_the_saved_download(world):
    session = interrupted(world)
    assert session.cancel()
    assert world[2].load() is None and not partial_dir(session.request).exists()
    assert session.state is State.READY


def test_cancel_after_restore_returns_to_the_link(world):
    interrupted(world)
    session = new_session(world[0], world[2])
    session.restore(world[2].load())
    session.cancel()
    assert session.state is State.IDLE


@pytest.mark.parametrize("content", [
    "not json", "[]", "{}", '{"version": 99}',
    '{"version": 1, "url": 5}'])
def test_damaged_saved_file_is_ignored(tmp_path, content):
    path = tmp_path / "pending.json"
    path.write_text(content)
    assert PendingStore(path).load() is None


def test_saved_choices_round_trip(tmp_path):
    store = PendingStore(tmp_path / "pending.json")
    request = DownloadRequest(
        URL, tmp_path, None, 720, ConnectionMode.DIRECT,
        overwrite=True, mode=DownloadMode.VIDEO_ONLY, streams=PINS)
    store.save(PendingDownload("youtube", "T", request))
    assert store.load() == PendingDownload("youtube", "T", request)


def test_retry_schedule():
    assert RETRY_DELAYS == (15, 30, 60, 120, 300)
    retry = AutoRetry((2, 3))
    assert retry.schedule() and retry.remaining == 2
    assert not retry.tick() and retry.tick() and not retry.waiting
    assert retry.schedule() and retry.remaining == 3
    retry.stop()
    assert not retry.tick() and not retry.schedule() and retry.used_up
    retry.reset()
    assert retry.schedule() and retry.attempt == 1


def test_automatic_retry_is_off_by_default(tmp_path):
    settings = Settings(tmp_path / "s.json")
    assert settings.auto_retry is False
    settings.auto_retry = True
    assert Settings(tmp_path / "s.json").auto_retry is True


def test_a_new_download_never_continues_leftover_data(world):
    engine, site, store, folder = world
    leftover = partial_dir(DownloadRequest(URL, folder.resolve())) / "n.mp4.part"
    leftover.parent.mkdir(parents=True)
    leftover.write_text("from an earlier download")
    session = new_session(engine, store)
    session.finish(session.begin_fetch(URL, ConnectionMode.SYSTEM_PROXY)())
    seen = []
    original = engine._streamer
    engine._streamer = lambda *a: seen.append(leftover.exists()) or original(*a)
    site.script = [OK]
    session.finish(session.begin_download(
        folder, "n", lambda p: None, lambda m: None)())
    assert seen == [False]


def test_saved_link_must_be_a_web_link(tmp_path):
    store = PendingStore(tmp_path / "pending.json")
    store.save(PendingDownload("video_link", "T",
                               DownloadRequest("file:///x", tmp_path)))
    assert store.load() is None


REFUSED = ("[WinError 10061] No connection could be made because the target "
           "machine actively refused it")


@pytest.mark.parametrize("error_line", [
    f"ERROR: [download] Got error: {REFUSED}. Giving up after 5 retries",
    "ERROR: fragment 1 not found, unable to continue"])
def test_lost_connection_during_fragments_is_a_network_error(error_line):
    output = f"[download] Got error: {REFUSED}. Retrying fragment 1 (1/5)...\n"
    assert classify_download(error_line, output + error_line) is ErrorKind.NETWORK


def test_a_fragment_missing_on_the_server_is_not_a_network_error():
    error = "ERROR: fragment 1 not found, unable to continue"
    output = "[download] Got error: HTTP Error 404: Not Found. Retrying (1/5)"
    assert classify_download(error, output) is ErrorKind.UNKNOWN
