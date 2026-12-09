import json
import subprocess

import pytest

from app.core.models import ConnectionMode
from app.engine.errors import EngineError, ErrorKind, classify
from app.engine.process import ProcessResult
from app.engine.ytdlp import REQUIRED_TOOLS, YtDlpEngine, validate_url

URL = "https://example.com/watch?v=1&list=2"

SAMPLE = {
    "id": "1",
    "title": "تجربة Test",
    "duration": 65,
    "extractor_key": "Example",
    "formats": [
        {"format_id": "sb0", "vcodec": "none", "acodec": "none"},
        {"format_id": "a", "vcodec": "none", "acodec": "opus"},
        {"format_id": "v1", "vcodec": "vp9", "acodec": "none", "height": 1080},
        {"format_id": "av", "vcodec": "avc1", "acodec": "mp4a", "height": 360},
    ],
}


@pytest.fixture
def tools(tmp_path):
    for name in REQUIRED_TOOLS:
        (tmp_path / name).touch()
    return tmp_path


def engine_returning(tools, code=0, stdout="", stderr=""):
    return YtDlpEngine(tools, lambda cmd, timeout: ProcessResult(code, stdout, stderr))


def failure_kind(engine, url=URL):
    with pytest.raises(EngineError) as caught:
        engine.get_video_info(url)
    return caught.value.kind


def test_reads_details(tools):
    info = engine_returning(tools, stdout=json.dumps(SAMPLE)).get_video_info(URL)
    assert info.title == "تجربة Test"
    assert info.video_qualities == [1080, 360]
    assert info.has_audio
    assert len(info.formats) == 3  # storyboard skipped


def test_command_ends_with_separator_and_url(tools):
    command = YtDlpEngine(tools).build_info_command(URL)
    assert command[-2:] == ["--", URL]


@pytest.mark.parametrize("bad", ["", "hello", "--exec=calc", "ftp://a/b",
                                 "https://", "https://a.com/x y"])
def test_rejects_bad_links(bad):
    with pytest.raises(EngineError):
        validate_url(bad)


def test_playlist_is_reported(tools):
    engine = engine_returning(tools, stdout='{"_type": "playlist", "entries": []}')
    assert failure_kind(engine) is ErrorKind.PLAYLIST


@pytest.mark.parametrize("stdout", ["", "not json", "null"])
def test_unreadable_output(tools, stdout):
    assert failure_kind(engine_returning(tools, stdout=stdout)) is ErrorKind.TOOL_PROBLEM


def test_failure_is_classified(tools):
    engine = engine_returning(
        tools, code=1, stderr="ERROR: [youtube] x: Video unavailable")
    assert failure_kind(engine) is ErrorKind.UNAVAILABLE


def test_error_line_wins_over_warning(tools):
    stderr = "WARNING: timed out, retrying\nERROR: Unsupported URL: https://a.com"
    engine = engine_returning(tools, code=1, stderr=stderr)
    assert failure_kind(engine) is ErrorKind.UNSUPPORTED_SITE


@pytest.mark.parametrize("text, kind", [
    ("Failed to resolve 'x' ([Errno 11001] getaddrinfo failed)", ErrorKind.NETWORK),
    ("HTTP Error 429: Too Many Requests", ErrorKind.RATE_LIMITED),
    ("Sign in to confirm you're not a bot", ErrorKind.SIGN_IN_REQUIRED),
    ("something new", ErrorKind.UNKNOWN),
])
def test_classify(text, kind):
    assert classify(text) is kind


def test_missing_tools(tmp_path):
    assert failure_kind(YtDlpEngine(tmp_path)) is ErrorKind.TOOL_MISSING


def test_timeout(tools):
    def slow(command, timeout):
        raise subprocess.TimeoutExpired(command, timeout)

    assert failure_kind(YtDlpEngine(tools, slow)) is ErrorKind.TIMEOUT


def test_system_proxy_is_the_default(tools):
    command = YtDlpEngine(tools).build_info_command(URL)
    assert not any(part.startswith("--proxy") for part in command)


@pytest.mark.parametrize("connection, expected", [
    (ConnectionMode.SYSTEM_PROXY, False),
    (ConnectionMode.DIRECT, True),
])
def test_connection_mode_reaches_yt_dlp_once(tools, connection, expected):
    commands = []

    def runner(command, timeout):
        commands.append(command)
        return ProcessResult(0, json.dumps(SAMPLE), "")

    YtDlpEngine(tools, runner).get_video_info(URL, connection)
    assert len(commands) == 1  # one yt-dlp run per request
    assert ("--proxy=" in commands[0]) is expected
    assert commands[0][-2:] == ["--", URL]


def test_failure_does_not_switch_connection_or_rerun(tools):
    commands = []

    def runner(command, timeout):
        commands.append(command)
        return ProcessResult(1, "", "ERROR: Sign in to confirm you're not a bot")

    assert failure_kind(YtDlpEngine(tools, runner)) is ErrorKind.SIGN_IN_REQUIRED
    assert len(commands) == 1
    assert "--proxy=" not in commands[0]


@pytest.mark.parametrize("width, height, label", [
    (1920, 1080, 1080),   # landscape
    (1080, 1920, 1080),   # vertical
    (1920, 800, 800),     # wide
    (None, 720, 720),     # width unknown
])
def test_quality_label(tools, width, height, label):
    data = {"id": "1", "formats": [
        {"vcodec": "vp9", "acodec": "none", "width": width, "height": height}]}
    info = engine_returning(tools, stdout=json.dumps(data)).get_video_info(URL)
    assert info.video_qualities == [label]


def test_speed_limit_goes_into_the_download_command(tools, tmp_path):
    from app.core.models import DownloadRequest
    engine = YtDlpEngine(tools)
    request = DownloadRequest(URL, tmp_path, "n")
    assert "--limit-rate" not in engine.build_download_command(request)
    engine.rate_limit_kb = 500
    command = engine.build_download_command(request)
    assert command[command.index("--limit-rate") + 1] == "500K"
