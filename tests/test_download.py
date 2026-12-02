import subprocess
import sys
from pathlib import Path

import pytest

from app.core.filenames import MAX_NAME_LENGTH, sanitize_filename
from app.core.models import ConnectionMode, DownloadRequest
from app.engine.errors import EngineError, ErrorKind
from app.engine.process import stream_process
from app.engine.ytdlp import REQUIRED_TOOLS, YtDlpEngine, parse_progress

URL = "https://example.com/v?v=1"


@pytest.fixture
def tools(tmp_path):
    folder = tmp_path / "tools"
    folder.mkdir()
    for name in REQUIRED_TOOLS:
        (folder / name).touch()
    return folder


class FakeStreamer:
    """Plays back one (exit code, output lines) pair per attempt."""

    def __init__(self, *attempts):
        self.attempts = list(attempts)
        self.commands = []

    def __call__(self, command, on_line, idle_timeout):
        self.commands.append(command)
        code, lines = self.attempts.pop(0)
        for line in lines:
            on_line(line)
        return code


OK = (0, ["[download] Destination: a.mp4", "PROGRESS|50|100|NA|10.5|5",
          "FINALPATH|C:/x/فيديو.mp4"])
NETWORK = (1, ["ERROR: unable to download video data: Read timed out."])


def run(tools, tmp_path, *attempts, **options):
    streamer = FakeStreamer(*attempts)
    waits, progress = [], []
    engine = YtDlpEngine(tools, streamer=streamer, sleep=waits.append)
    request = DownloadRequest(URL, tmp_path / "out", **options)
    try:
        outcome = engine.download(request, progress.append)
    except EngineError as exc:
        outcome = exc.kind
    return outcome, streamer.commands, waits, progress


def test_success_reports_path_and_progress(tools, tmp_path):
    result, commands, waits, progress = run(tools, tmp_path, OK)
    assert result.path == Path("C:/x/فيديو.mp4")
    assert progress[0].percent == 50
    assert len(commands) == 1 and not waits
    assert (tmp_path / "out").is_dir()


def test_network_failure_retries_once_with_same_command(tools, tmp_path):
    result, commands, waits, _ = run(tools, tmp_path, NETWORK, OK)
    assert result.path
    assert commands[0] == commands[1] and len(waits) == 1


def test_gives_up_after_second_network_failure(tools, tmp_path):
    result, commands, _, _ = run(tools, tmp_path, NETWORK, NETWORK)
    assert result is ErrorKind.NETWORK and len(commands) == 2


@pytest.mark.parametrize("message, kind", [
    ("Sign in to confirm you're not a bot", ErrorKind.SIGN_IN_REQUIRED),
    ("HTTP Error 429: Too Many Requests", ErrorKind.RATE_LIMITED),
    ("unable to open for writing: [Errno 13] Permission denied",
     ErrorKind.FILE_PROBLEM),
])
def test_other_failures_are_not_retried(tools, tmp_path, message, kind):
    result, commands, _, _ = run(tools, tmp_path, (1, [f"ERROR: {message}"]))
    assert result is kind and len(commands) == 1


def test_existing_file_is_reported(tools, tmp_path):
    result, *_ = run(tools, tmp_path,
                     (0, ["[download] a.mp4 has already been downloaded"]))
    assert result.already_existed


def test_playlist_is_reported(tools, tmp_path):
    result, *_ = run(tools, tmp_path, (0, ["[download] Downloading playlist: x"]))
    assert result is ErrorKind.PLAYLIST


def test_success_without_a_file_is_a_failure(tools, tmp_path):
    result, *_ = run(tools, tmp_path, (0, []))
    assert result is ErrorKind.UNKNOWN


def test_command_options(tools, tmp_path):
    _, commands, _, _ = run(tools, tmp_path, OK, name="My: 100% $HOME",
                            max_quality=480, connection=ConnectionMode.DIRECT)
    command = commands[0]
    assert command[command.index("--output") + 1] == "My_ 100_ _HOME.%(ext)s"
    assert command[command.index("--format-sort") + 1] == "res:480"
    for option in ("--proxy=", "--no-simulate", "--no-overwrites", "--continue",
                   "--flat-playlist", "--abort-on-unavailable-fragments"):
        assert option in command
    assert command[-2:] == ["--", URL]


def test_default_name_and_connection(tools, tmp_path):
    command = run(tools, tmp_path, OK)[1][0]
    assert "[%(id)s]" in command[command.index("--output") + 1]
    assert "--proxy=" not in command and "--format-sort" not in command


def test_partial_folder_differs_per_link(tools, tmp_path):
    engine = YtDlpEngine(tools)
    def temp(url):
        command = engine.build_download_command(DownloadRequest(url, tmp_path, "n"))
        return next(a for a in command if a.startswith("temp:"))
    assert temp(URL) == temp(URL) != temp(URL + "2")


def test_unusable_name(tools, tmp_path):
    result, commands, _, _ = run(tools, tmp_path, name="...")
    assert result is ErrorKind.FILE_PROBLEM and not commands


@pytest.mark.parametrize("raw, safe", [
    ("a<b>c:d", "a_b_c_d"), ("  name. . ", "name"), ("CON", "_CON"),
    ("lpt1.backup", "_lpt1.backup"), ("..\\..\\x", ".._.._x"), ("~me", "me"),
    ("أغنية", "أغنية"), ("???", ""), ("", ""),
])
def test_sanitize(raw, safe):
    assert sanitize_filename(raw) == safe


def test_sanitize_limits_length():
    assert len(sanitize_filename("a" * 500)) == MAX_NAME_LENGTH


def test_progress_with_unknown_values():
    progress = parse_progress("PROGRESS|10|NA|40.0|NA|NA")
    assert progress.percent == 25 and progress.speed is None
    assert parse_progress("PROGRESS|NA|NA|NA|NA|NA").percent is None
    assert parse_progress("PROGRESS|broken") is None


def test_stream_process_reads_both_outputs():
    code = "import sys; print('a', flush=True); print('b', file=sys.stderr); sys.exit(2)"
    lines = []
    assert stream_process([sys.executable, "-c", code], lines.append, 30) == 2
    assert sorted(lines) == ["a", "b"]


def test_stream_process_stops_a_silent_process_tree():
    code = ("import subprocess, sys, time; "
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            "time.sleep(60)")
    with pytest.raises(subprocess.TimeoutExpired):
        stream_process([sys.executable, "-c", code], lambda line: None, 2)


def test_finished_partial_stream_is_not_an_existing_file(tools, tmp_path):
    lines = ["[download] C:\\x\\.incomplete\\ab\\a.f137.mp4 has already been downloaded",
             "FINALPATH|C:/x/a.mp4"]
    result, *_ = run(tools, tmp_path, (0, lines))
    assert not result.already_existed


def test_a_guessed_total_does_not_flicker():
    from app.core.combine import ProgressCombiner
    from app.core.models import Progress
    combiner = ProgressCombiner([])
    totals = []
    for done, guess in [(1, 1000), (2, 1060), (3, 960), (4, 1040), (5, 990)]:
        shown = combiner.combine(Progress(
            downloaded_bytes=done, total_bytes=guess, speed=1.0,
            eta_seconds=None, total_is_estimate=True))
        totals.append(shown.total_bytes)
    assert totals == [1000] * 5
    big = combiner.combine(Progress(
        downloaded_bytes=2, total_bytes=2000, speed=1.0,
        eta_seconds=None, total_is_estimate=True))
    assert big.total_bytes == 2000  # a clearly different guess is accepted


def test_the_size_from_the_details_is_kept_while_downloading():
    from app.core.combine import ProgressCombiner
    from app.core.models import Progress
    combiner = ProgressCombiner([("v", 1000)])
    shown = []
    for done, guess in [(1, 400), (2, 2500), (3, 800), (4, None)]:
        shown.append(combiner.combine(Progress(
            downloaded_bytes=done, total_bytes=guess, speed=1.0,
            eta_seconds=None, total_is_estimate=True, part_id="v")).total_bytes)
    assert shown == [1000] * 4
    over = combiner.combine(Progress(
        downloaded_bytes=1200, total_bytes=900, speed=1.0, eta_seconds=None,
        total_is_estimate=True, part_id="v"))
    assert over.total_bytes == 1200  # never below what is downloaded
    exact = ProgressCombiner([("v", 1000)]).combine(Progress(
        downloaded_bytes=5, total_bytes=1500, speed=1.0, eta_seconds=None,
        total_is_estimate=False, part_id="v"))
    assert exact.total_bytes == 1500  # an exact size from yt-dlp wins
