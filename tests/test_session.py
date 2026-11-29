import json
import sys
import threading
from pathlib import Path

import pytest

from app.core.models import ConnectionMode, DownloadRequest
from app.core.session import INFO_MAX_AGE_SECONDS, DownloadSession, OutcomeKind, State
from app.engine.errors import ErrorKind
from app.engine.process import ProcessResult, ProcessStopped, run_process, stream_process
from app.engine.ytdlp import REQUIRED_TOOLS, YtDlpEngine, partial_dir
from app.infra.settings import Settings

URL = "https://example.com/v?v=1"
INFO = json.dumps({"id": "1", "title": "Title", "formats": [{"format_id": "22"}]})
CHOSEN = 'CHOSEN|{"format_id": "22"}'
DONE = ["FINALPATH|C:/x/a.mp4"]


class Fake:
    """Stands in for yt-dlp. Each download plays the next scripted behavior."""

    def __init__(self):
        self.commands = []
        self.saved_info = []
        self.script = []
        self.request = None

    def run(self, command, timeout, stop=None):
        if stop is not None and stop.is_set():
            raise ProcessStopped
        return ProcessResult(0, INFO, "")

    def stream(self, command, on_line, idle_timeout, stop=None):
        self.commands.append(command)
        if "--load-info-json" in command:
            path = Path(command[command.index("--load-info-json") + 1])
            self.saved_info.append((path, path.read_text(encoding="utf-8")))
        action = self.script.pop(0)
        on_line("CHOSENPARTS|NA")     # like yt-dlp: before any data arrives
        on_line(CHOSEN)
        temp = next(a for a in command if a.startswith("temp:"))[5:]
        Path(temp).mkdir(parents=True, exist_ok=True)
        part = Path(temp) / "a.part"
        part.write_text("x")
        if action == "wait":          # runs until asked to stop
            assert stop.wait(5)
            raise ProcessStopped
        code, lines = action
        for line in lines:
            on_line(line)
        if code == 0:
            part.unlink()
        return code


@pytest.fixture
def setup(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in REQUIRED_TOOLS:
        (tools / name).touch()
    fake = Fake()
    engine = YtDlpEngine(tools, fake.run, fake.stream, sleep=lambda s: None)
    now = [1000.0]
    session = DownloadSession(engine, clock=lambda: now[0])
    return session, fake, tmp_path / "out", now


def fetch(session):
    return session.finish(session.begin_fetch(URL, ConnectionMode.DIRECT)())


def start(session, folder, name="n"):
    return session.begin_download(folder, name, lambda p: None, lambda m: None)


def resume(session):
    return session.begin_resume(lambda p: None, lambda m: None)


def run_in_thread(session, job, action):
    outcomes = []
    thread = threading.Thread(target=lambda: outcomes.append(job()))
    thread.start()
    action()
    thread.join(5)
    return session.finish(outcomes[0])


def partial(session):
    return partial_dir(session.request)


def test_download_reuses_fetched_details_then_deletes_them(setup):
    session, fake, folder, _ = setup
    fetch(session)
    assert session.state is State.READY and session.info.title == "Title"
    fake.script = [(0, DONE)]
    report = session.finish(start(session, folder)())
    assert report.outcome.kind is OutcomeKind.COMPLETED
    command = fake.commands[0]
    assert "--load-info-json" in command and URL not in command
    assert "--proxy=" in command           # same connection as the fetch
    path, text = fake.saved_info[0]
    assert text == INFO and not path.exists()
    assert not partial(session).exists() and session.state is State.READY


def test_old_details_are_not_reused(setup):
    session, fake, folder, now = setup
    fetch(session)
    now[0] += INFO_MAX_AGE_SECONDS + 1
    fake.script = [(0, DONE)]
    session.finish(start(session, folder)())
    assert fake.commands[0][-1] == URL


def test_stop_keeps_partial_files_and_resume_uses_the_link(setup):
    session, fake, folder, _ = setup
    fetch(session)
    fake.script = ["wait", (0, DONE)]
    report = run_in_thread(session, start(session, folder), session.request_stop)
    assert report.outcome.kind is OutcomeKind.STOPPED
    assert session.state is State.PAUSED
    assert partial(session).exists()
    assert not fake.saved_info[0][0].exists()
    first_request = session.request
    session.finish(resume(session)())
    assert session.request == first_request
    # Resume reads the details again and asks for exactly the same stream.
    command = fake.commands[1]
    assert command[command.index("--format") + 1] == "22"
    assert "--load-info-json" in command and "--format-sort" not in command
    assert session.state is State.READY


def test_cancel_while_downloading_deletes_only_partial_files(setup):
    session, fake, folder, _ = setup
    fetch(session)
    folder.mkdir()
    (folder / "keep.mp4").write_text("finished")
    other = folder / ".incomplete" / "other"
    other.mkdir(parents=True)
    fake.script = ["wait"]
    report = run_in_thread(session, start(session, folder), session.cancel)
    assert report.cancelled and not report.cleanup_failed
    assert not partial(session).exists()
    assert (folder / "keep.mp4").exists() and other.exists()
    assert session.state is State.READY


def test_failure_pauses_and_cancel_then_cleans_up(setup):
    session, fake, folder, _ = setup
    fetch(session)
    fake.script = [(1, ["ERROR: HTTP Error 429: Too Many Requests"])]
    report = session.finish(start(session, folder)())
    assert report.outcome.error.kind is ErrorKind.RATE_LIMITED
    assert session.state is State.PAUSED and partial(session).exists()
    assert session.cancel()
    assert session.state is State.READY and not partial(session).exists()


def test_network_retry_does_not_reuse_saved_details(setup):
    session, fake, folder, _ = setup
    fetch(session)
    fake.script = [(1, ["ERROR: Read timed out"]), (0, DONE)]
    reads = []
    original = session._engine._runner
    session._engine._runner = lambda *a: reads.append(a) or original(*a)
    job = start(session, folder)
    # No real waiting in the test: the stop event's wait returns "not stopped".
    session._stop.wait = lambda timeout=None: False
    session.finish(job())
    assert "--load-info-json" in fake.commands[0]
    # The details are read afresh, and the same stream is requested again.
    assert len(reads) == 1
    assert fake.commands[1][fake.commands[1].index("--format") + 1] == "22"
    assert fake.saved_info[0][0] != fake.saved_info[1][0]


def test_finishing_before_cancel_takes_effect_keeps_the_file(setup):
    session, fake, folder, _ = setup
    fetch(session)
    fake.script = [(0, DONE)]
    outcome = start(session, folder)()
    session.cancel()
    report = session.finish(outcome)
    assert report.outcome.kind is OutcomeKind.COMPLETED and not report.cancelled


def test_cancel_during_fetch(setup):
    session, *_ = setup
    job = session.begin_fetch(URL, ConnectionMode.SYSTEM_PROXY)
    session.cancel()
    report = session.finish(job())
    assert report.cancelled and session.state is State.IDLE


def test_changed_link_discards_details(setup):
    session, *_ = setup
    fetch(session)
    session.invalidate()
    assert session.state is State.IDLE and session.info is None


def test_bad_link_returns_failure(setup):
    session, *_ = setup
    report = session.finish(session.begin_fetch("hello", ConnectionMode.DIRECT)())
    assert report.outcome.error.kind is ErrorKind.INVALID_URL
    assert session.state is State.IDLE


def test_actions_are_rejected_in_the_wrong_state(setup):
    session, _, folder, _ = setup
    with pytest.raises(RuntimeError):
        start(session, folder)
    with pytest.raises(RuntimeError):
        resume(session)


@pytest.mark.parametrize("runner", [
    lambda command, stop: run_process(command, 30, stop),
    lambda command, stop: stream_process(command, lambda line: None, 30, stop),
])
def test_real_processes_can_be_stopped(runner):
    code = ("import subprocess, sys, time; "
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "time.sleep(60)")
    stop = threading.Event()
    threading.Timer(1.0, stop.set).start()
    with pytest.raises(ProcessStopped):
        runner([sys.executable, "-c", code], stop)


def test_settings_round_trip_and_damaged_file(tmp_path):
    path = tmp_path / "sub" / "settings.json"
    settings = Settings(path)
    assert settings.download_folder == Path.home() / "Downloads"
    settings.download_folder = tmp_path / "فيديو"
    assert Settings(path).download_folder == tmp_path / "فيديو"
    path.write_text("{broken", encoding="utf-8")
    assert settings.download_folder == Path.home() / "Downloads"
