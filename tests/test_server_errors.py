"""HTTP 502/503/504: how they're named and how carefully they're retried."""

import importlib.util
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from app.core.models import ConnectionMode, DownloadRequest
from app.core.retry import RETRY_DELAYS, AutoRetry
from app.core.session import DownloadSession
from app.engine.errors import EngineError, ErrorKind, classify, classify_download
from app.engine.process import ProcessResult
from app.engine.ytdlp import REQUIRED_TOOLS, YtDlpEngine
from app.sites.video_link.rules import VIDEO_LINK
from app.sites.youtube.rules import YOUTUBE

URL = "https://example.com/v"
INFO = '{"id": "1", "title": "T", "formats": [{"format_id": "1", "height": 360}]}'


@pytest.mark.parametrize("code", [502, 503, 504])
def test_server_errors_have_their_own_kind(code):
    line = f"ERROR: unable to download video data: HTTP Error {code}: Whatever"
    assert classify(line) is ErrorKind.SERVER_UNAVAILABLE


@pytest.mark.parametrize("cause, kind", [
    ("HTTP Error 503: Service Unavailable", ErrorKind.SERVER_UNAVAILABLE),
    ("HTTP Error 429: Too Many Requests", ErrorKind.RATE_LIMITED),
])
def test_cause_of_a_missing_fragment_is_found(cause, kind):
    output = f"[download] Got error: {cause}. Giving up after 5 retries"
    errors = "ERROR: fragment 1 not found, unable to continue"
    assert classify_download(errors, output) is kind


def test_rate_limit_wins_over_a_server_error():
    output = ("[download] Got error: HTTP Error 429: Too Many Requests.\n"
              "[download] Got error: HTTP Error 503: Service Unavailable.")
    errors = "ERROR: fragment 1 not found, unable to continue"
    assert classify_download(errors, output) is ErrorKind.RATE_LIMITED


def run_failing(tmp_path, message, **options):
    """Download against a fake yt-dlp that always fails. Returns the attempts."""
    tools = tmp_path / "tools"
    tools.mkdir(exist_ok=True)
    for name in REQUIRED_TOOLS:
        (tools / name).touch()
    attempts, statuses = [], []

    def stream(command, on_line, idle_timeout, stop=None):
        attempts.append(command)
        on_line(f"ERROR: {message}")
        return 1

    engine = YtDlpEngine(tools, lambda *a: ProcessResult(0, INFO, ""), stream,
                         sleep=lambda seconds: None)
    with pytest.raises(EngineError) as caught:
        engine.download(DownloadRequest(URL, tmp_path / "out"),
                        on_status=statuses.append, **options)
    return len(attempts), caught.value.kind, statuses


def test_a_server_error_gets_the_quick_second_attempt(tmp_path):
    attempts, kind, statuses = run_failing(tmp_path, "HTTP Error 503: x")
    assert (attempts, kind) == (2, ErrorKind.SERVER_UNAVAILABLE)
    assert any("Server or proxy unavailable" in s for s in statuses)


def test_a_careful_source_gets_no_quick_attempt_after_a_server_error(tmp_path):
    attempts, _, _ = run_failing(
        tmp_path, "HTTP Error 503: x", quick_server_retry=False)
    assert attempts == 1


def test_a_careful_source_still_retries_network_errors_quickly(tmp_path):
    attempts, _, _ = run_failing(
        tmp_path, "getaddrinfo failed", quick_server_retry=False)
    assert attempts == 2


def test_too_many_requests_is_never_retried(tmp_path):
    attempts, kind, _ = run_failing(tmp_path, "HTTP Error 429: Too Many Requests")
    assert (attempts, kind) == (1, ErrorKind.RATE_LIMITED)


@pytest.mark.parametrize("quick, expected", [(True, 2), (False, 1)])
def test_the_session_passes_the_choice_to_the_engine(tmp_path, quick, expected):
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in REQUIRED_TOOLS:
        (tools / name).touch()
    attempts = []

    def stream(command, on_line, idle_timeout, stop=None):
        attempts.append(command)
        on_line("ERROR: HTTP Error 504: Gateway Timeout")
        return 1

    engine = YtDlpEngine(tools, lambda *a: ProcessResult(0, INFO, ""), stream,
                         sleep=lambda seconds: None)
    session = DownloadSession(engine, quick_server_retry=quick)
    session.finish(session.begin_fetch(URL, ConnectionMode.DIRECT)())
    job = session.begin_download(
        tmp_path / "out", "n", lambda p: None, lambda m: None)
    # The real wait between attempts uses the stop event: don't sit through it.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("app.engine.ytdlp.RETRY_DELAY_SECONDS", 0)
        session.finish(job())
    assert len(attempts) == expected


def test_only_youtube_is_careful():
    assert YOUTUBE.server_retry_delays == (60, 300)
    assert VIDEO_LINK.server_retry_delays is None


def scheduled(retry, limited=None):
    """The wait that was scheduled, or None if no retry is allowed."""
    if not retry.schedule(limited):
        return None
    wait = retry.remaining
    retry.stop()
    return wait


def test_youtube_server_errors_get_two_retries():
    retry = AutoRetry()
    assert scheduled(retry, (60, 300)) == 60
    assert (retry.number, retry.limit) == (1, 2)
    assert scheduled(retry, (60, 300)) == 300
    assert (retry.number, retry.limit) == (2, 2)
    assert scheduled(retry, (60, 300)) is None
    retry.reset()  # the user clicked Resume
    assert scheduled(retry, (60, 300)) == 60


def test_mixed_errors_never_exceed_the_overall_limit():
    retry = AutoRetry()
    for wait in RETRY_DELAYS[:4]:
        assert scheduled(retry) == wait
    assert scheduled(retry, (60, 300)) == 60
    assert scheduled(retry, (60, 300)) is None
    assert scheduled(retry) is None


def test_the_local_test_server_fails_only_when_asked(tmp_path):
    path = Path(__file__).parents[1] / "scripts" / "flaky_server.py"
    spec = importlib.util.spec_from_file_location("flaky_server", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    (tmp_path / "a.txt").write_text("hello")
    server = module.make_server(tmp_path, 0)  # any free port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/a.txt"
    # Never send this local request through a proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        assert opener.open(url, timeout=5).read() == b"hello"
        for code in module.ERRORS:
            (tmp_path / module.CONTROL_FILE).write_text(f"{code}\r\n")
            with pytest.raises(urllib.error.HTTPError) as caught:
                opener.open(url, timeout=5)
            assert caught.value.code == code
        (tmp_path / module.CONTROL_FILE).unlink()
        assert opener.open(url, timeout=5).read() == b"hello"
    finally:
        server.shutdown()
        server.server_close()


def test_the_local_test_server_can_be_slowed_down(tmp_path):
    path = Path(__file__).parents[1] / "scripts" / "flaky_server.py"
    spec = importlib.util.spec_from_file_location("flaky_server", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    data = b"x" * 40_000
    (tmp_path / "a.bin").write_bytes(data)
    server = module.make_server(tmp_path, 0, rate_kb=100)  # about 0.4 seconds
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/a.bin"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        started = time.monotonic()
        assert opener.open(url, timeout=10).read() == data
        assert time.monotonic() - started >= 0.3
    finally:
        server.shutdown()
        server.server_close()
