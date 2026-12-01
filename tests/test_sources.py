from pathlib import Path

import pytest

from app.core.formatting import format_progress, format_size
from app.core.models import ConnectionMode, DownloadRequest
from app.engine.errors import EngineError, ErrorKind
from app.engine.ytdlp import (
    REQUIRED_TOOLS,
    YtDlpEngine,
    output_folders,
    parse_progress,
    partial_dir,
)
from app.infra.settings import Settings
from app.sites.registry import SOURCES, get_source, source_for

URL = "https://example.com/v?v=1"


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=a", "https://youtu.be/a",
    "https://m.youtube.com/shorts/a", "https://MUSIC.YouTube.com/watch?v=a",
    "https://www.youtube-nocookie.com/embed/a",
])
def test_youtube_links(url):
    assert source_for(url).id == "youtube"


@pytest.mark.parametrize("url", [
    "https://commons.wikimedia.org/wiki/File:a.webm",
    "https://notyoutube.com/a", "https://youtube.com.example.org/a",
    "https://example.org/?u=https://youtube.com/watch",
    "https://youtube.com@example.org/a",
])
def test_other_links(url):
    assert source_for(url).id == "video_link"


@pytest.mark.parametrize("text", ["", "hello", "youtube.com/watch", "ftp://x/a"])
def test_not_a_web_address(text):
    assert source_for(text) is None


def test_registry():
    assert len({s.id for s in SOURCES}) == len(SOURCES)
    assert get_source("unknown") is SOURCES[0]
    assert "youtube:skip=hls" in get_source("youtube").ytdlp_args
    assert get_source("video_link").ytdlp_args == ()


def test_source_options_reach_both_commands(tmp_path):
    engine = YtDlpEngine(tmp_path)
    extra = get_source("youtube").ytdlp_args
    info = engine.build_info_command(URL, ConnectionMode.DIRECT, extra)
    download = engine.build_download_command(
        DownloadRequest(URL, tmp_path, extra_args=extra))
    for command in (info, download):
        assert "youtube:skip=hls" in command and command[-2:] == ["--", URL]
    assert "youtube:skip=hls" not in engine.build_info_command(URL)


class Overwriter:
    """Creates the staged file the way yt-dlp would."""

    def __init__(self, request, code=0, report="final"):
        self.staging, _ = output_folders(request)
        self.code, self.report = code, report

    def __call__(self, command, on_line, idle_timeout):
        assert f"home:{self.staging}" in command
        assert "--no-overwrites" in command and "--continue" in command
        assert "--force-overwrites" not in command
        self.staging.mkdir(parents=True, exist_ok=True)
        new = self.staging / "n.mp4"
        new.write_text("new")
        if self.code:
            on_line("ERROR: HTTP Error 429: Too Many Requests")
        elif self.report == "final":
            on_line(f"FINALPATH|{new}")
        else:
            on_line(f"[download] {new} has already been downloaded")
        return self.code


@pytest.fixture
def overwrite(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in REQUIRED_TOOLS:
        (tools / name).touch()
    folder = (tmp_path / "out").resolve()
    folder.mkdir()
    old = folder / "n.mp4"
    old.write_text("old")
    return tools, DownloadRequest(URL, folder, "n", overwrite=True), old


@pytest.mark.parametrize("report", ["final", "already downloaded"])
def test_overwrite_replaces_after_success(overwrite, report):
    tools, request, old = overwrite
    engine = YtDlpEngine(tools, streamer=Overwriter(request, report=report))
    result = engine.download(request)
    assert result.path == old and old.read_text() == "new"
    assert not result.already_existed
    assert not partial_dir(request).exists()


def test_failed_overwrite_keeps_the_old_file(overwrite):
    tools, request, old = overwrite
    engine = YtDlpEngine(tools, streamer=Overwriter(request, code=1))
    with pytest.raises(EngineError):
        engine.download(request)
    assert old.read_text() == "old"
    assert engine.discard_partial(request)
    assert old.read_text() == "old" and not partial_dir(request).exists()


def test_locked_old_file_is_reported_and_kept(overwrite, monkeypatch):
    tools, request, old = overwrite

    def locked(self, target):
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "replace", locked)
    engine = YtDlpEngine(tools, streamer=Overwriter(request))
    with pytest.raises(EngineError) as caught:
        engine.download(request)
    assert caught.value.kind is ErrorKind.FILE_PROBLEM
    assert old.read_text() == "old"


def test_progress_marks_estimates():
    exact = format_progress(parse_progress("PROGRESS|1048576|2097152|NA|NA|NA"))
    guess = format_progress(parse_progress("PROGRESS|1048576|NA|2097152|NA|NA"))
    assert "1.0 MiB / 2.0 MiB" in exact and "~" not in exact
    assert "1.0 MiB / ~2.0 MiB" in guess


def test_new_settings(tmp_path):
    path = tmp_path / "s.json"
    settings = Settings(path)
    assert settings.last_source == "" and not settings.youtube_remember_direct
    settings.youtube_remember_direct = True
    settings.last_source = "youtube"
    assert Settings(path).youtube_remember_direct
    assert Settings(path).last_source == "youtube"
    path.write_text('{"youtube_remember_direct": "yes"}', encoding="utf-8")
    assert not settings.youtube_remember_direct


@pytest.mark.parametrize("size, text", [
    (0, "0 B"),
    (900, "900 B"),
    (1024, "1 KiB"),
    (40 * 1024, "40 KiB"),
    (1023 * 1024, "1023 KiB"),
    (1024 * 1024 - 1, "1.0 MiB"),
    (5 * 1_048_576, "5.0 MiB"),
    (2 * 1_073_741_824, "2.00 GiB"),
])
def test_sizes_use_a_suitable_unit(size, text):
    assert format_size(size) == text


def test_slow_speed_is_not_shown_as_zero():
    line = format_progress(parse_progress("PROGRESS|1048576|2097152|NA|40960|NA"))
    assert "40 KiB/s" in line
