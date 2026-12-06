"""Download types, quality choices, size estimates and their safety rules."""

import json
from pathlib import Path

import pytest

from app.core.models import DownloadMode, DownloadRequest, StreamPin
from app.core.selection import (
    available_modes,
    default_quality,
    estimate_size,
    has_audio_only_stream,
    qualities,
)
from app.engine.errors import EngineError, ErrorKind, classify
from app.engine.ytdlp import (
    REQUIRED_TOOLS,
    YtDlpEngine,
    expected_name,
    output_folders,
    parse_video_info,
    partial_dir,
)

URL = "https://example.com/v?v=1"
VIDEO, AUDIO, SILENT = (
    DownloadMode.VIDEO_AUDIO, DownloadMode.AUDIO_ONLY, DownloadMode.VIDEO_ONLY)


def info_from(*formats):
    return parse_video_info(json.dumps(
        {"id": "1", "title": "T", "formats": list(formats)}))


def video(height, size, codec="vp9", **extra):
    return {"vcodec": codec, "acodec": "none", "height": height,
            "width": height * 16 // 9, "filesize": size, **extra}


def audio(size, codec="opus", **extra):
    return {"vcodec": "none", "acodec": codec, "filesize": size, **extra}


SEPARATE = info_from(
    video(2160, 9000), video(1080, 500), video(720, 300), video(360, 100),
    audio(40, language_preference=10), audio(70, language_preference=-1))
COMBINED = info_from(
    {"vcodec": "vp9", "acodec": "opus", "height": 480, "filesize": 200})


def test_all_types_when_streams_are_separate():
    assert available_modes(SEPARATE) == [VIDEO, AUDIO, SILENT]


def test_no_silent_video_without_a_separate_stream():
    assert available_modes(COMBINED) == [VIDEO, AUDIO]


def test_audio_site_offers_audio_only():
    assert available_modes(info_from(audio(10))) == [AUDIO]


def test_unknown_codecs_are_not_ruled_out():
    unknown = info_from({"format_id": "0", "ext": "mp4"})
    assert available_modes(unknown) == [VIDEO, AUDIO]
    assert qualities(unknown, VIDEO) == []


def test_quality_choices_follow_the_type():
    mixed = info_from(
        video(720, 1),
        {"vcodec": "avc1", "acodec": "mp4a", "height": 360, "filesize": 1})
    assert qualities(mixed, VIDEO) == [720, 360]
    assert qualities(mixed, SILENT) == [720]
    assert qualities(mixed, AUDIO) == []


@pytest.mark.parametrize("choices, expected", [
    ([2160, 1080, 720], 1080), ([720, 480], 720),
    ([2160, 1440], 1440), ([], None)])
def test_default_quality(choices, expected):
    assert default_quality(choices) == expected


def test_size_adds_video_and_original_language_audio():
    assert estimate_size(SEPARATE, VIDEO, 1080) == 540
    assert estimate_size(SEPARATE, SILENT, 720) == 300
    assert estimate_size(SEPARATE, AUDIO, None) == 40


def test_size_follows_codec_preference():
    info = info_from(video(1080, 800, "avc1.64"), video(1080, 500, "av01.0"),
                     audio(40))
    assert estimate_size(info, VIDEO, 1080) == 540


def test_size_of_a_combined_file_is_not_counted_twice():
    assert estimate_size(COMBINED, VIDEO, 480) == 200
    assert estimate_size(COMBINED, AUDIO, None) == 200  # the whole download


def test_size_is_unknown_if_any_part_is_unknown():
    info = info_from(video(720, 300), audio(None))
    assert estimate_size(info, VIDEO, 720) is None


@pytest.fixture
def tools(tmp_path):
    folder = tmp_path / "tools"
    folder.mkdir()
    for name in REQUIRED_TOOLS:
        (folder / name).touch()
    return folder


def option(command, name):
    return command[command.index(name) + 1]


@pytest.mark.parametrize("mode, selector, extract, sort", [
    (VIDEO, "bv*+ba/b", False, True),
    (AUDIO, "ba/w", True, False),
    (SILENT, "bv", False, True)])
def test_command_for_each_type(tools, tmp_path, mode, selector, extract, sort):
    command = YtDlpEngine(tools).build_download_command(
        DownloadRequest(URL, tmp_path, max_quality=720, mode=mode))
    assert option(command, "--format") == selector
    assert ("--extract-audio" in command) is extract
    assert ("--format-sort" in command) is sort
    assert "--audio-format" not in command  # not asked for MP3 here


def test_partial_files_are_separate_per_type_and_quality(tmp_path):
    folders = {
        partial_dir(DownloadRequest(URL, tmp_path, mode=m, max_quality=q))
        for m, q in [(VIDEO, 720), (VIDEO, 360), (SILENT, 720), (AUDIO, None)]}
    assert len(folders) == 4


def test_audio_never_downloads_straight_into_the_users_folder(tmp_path):
    home, temp = output_folders(DownloadRequest(URL, tmp_path, mode=AUDIO))
    assert home != tmp_path and tmp_path / ".incomplete" in home.parents
    assert temp != tmp_path


class Producer:
    """Acts like yt-dlp: writes a finished file into the "home" folder."""

    def __init__(self, name="a.opus", blocked=False):
        self.name, self.blocked = name, blocked

    def __call__(self, command, on_line, idle_timeout):
        home = Path(next(a for a in command if a.startswith("home:"))[5:])
        home.mkdir(parents=True, exist_ok=True)
        target = home / self.name
        if self.blocked:  # an earlier finished file is still waiting there
            target.write_text("earlier")
            on_line('WARNING: Cannot move file "x" out of temporary directory '
                    f'since "{target}" already exists. ')
        else:
            target.write_text("new")
        on_line(f"FINALPATH|{target}")
        return 0


def download_audio(tools, folder, producer, **options):
    engine = YtDlpEngine(tools, streamer=producer)
    return engine.download(DownloadRequest(URL, folder, mode=AUDIO, **options))


def test_audio_is_moved_into_the_folder_and_staging_removed(tools, tmp_path):
    out = tmp_path / "out"
    result = download_audio(tools, out, Producer())
    assert result.path == out / "a.opus" and not result.already_existed
    assert result.path.read_text() == "new"
    assert not (out / ".incomplete").exists()


def test_audio_does_not_replace_an_existing_file(tools, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.opus").write_text("old")
    result = download_audio(tools, out, Producer())
    assert result.already_existed and result.path == out / "a.opus"
    assert result.path.read_text() == "old"
    assert not (out / ".incomplete").exists()


def test_audio_overwrite_replaces_the_old_file(tools, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "a.opus").write_text("old")
    result = download_audio(tools, out, Producer(), overwrite=True)
    assert not result.already_existed and result.path.read_text() == "new"


def test_file_left_in_staging_is_still_delivered(tools, tmp_path):
    out = tmp_path / "out"
    result = download_audio(tools, out, Producer(blocked=True))
    assert result.path == out / "a.opus" and result.path.read_text() == "earlier"


def test_missing_format_is_not_reported_as_missing_video():
    assert classify("ERROR: [x] 1: Requested format is not available. Use --list"
                    ) is ErrorKind.FORMAT_UNAVAILABLE


def manifest(**top):
    segments = [{"url": "init"}, {"duration": 8.0}, {"duration": 2.0}]
    return parse_video_info(json.dumps({"id": "m", "title": "m", **top, "formats": [
        {"vcodec": "avc1", "acodec": "none", "height": 720, "tbr": 800,
         "manifest_url": "x", "fragments": segments},
        {"vcodec": "none", "acodec": "mp4a", "tbr": 80,
         "manifest_url": "x", "fragments": segments}]}))


def test_size_is_estimated_from_segment_lengths():
    assert estimate_size(manifest(), VIDEO, 720) == 880 * 125 * 10


def test_the_video_duration_is_preferred():
    assert estimate_size(manifest(duration=20), AUDIO, None) == 80 * 125 * 20


def test_no_estimate_if_segment_lengths_are_missing():
    info = parse_video_info(json.dumps({"id": "m", "formats": [
        {"vcodec": "none", "acodec": "mp4a", "tbr": 80,
         "fragments": [{"url": "a"}, {"url": "b"}, {"duration": 2.0}]}]}))
    assert estimate_size(info, AUDIO, None) is None


COMBINED_ONLY = info_from(
    {"vcodec": "vp9", "acodec": "opus", "height": 2160, "filesize": 9000},
    {"vcodec": "vp9", "acodec": "opus", "height": 360, "filesize": 300})


def test_a_site_without_audio_only_streams_uses_its_smallest_video():
    assert not has_audio_only_stream(COMBINED_ONLY)
    assert has_audio_only_stream(SEPARATE)
    assert estimate_size(COMBINED_ONLY, AUDIO, None) == 300


def test_mp3_is_asked_for_only_when_the_request_says_so(tools, tmp_path):
    engine = YtDlpEngine(tools)
    plain = engine.build_download_command(
        DownloadRequest(URL, tmp_path, mode=AUDIO))
    mp3 = engine.build_download_command(
        DownloadRequest(URL, tmp_path, mode=AUDIO, output="mp3"))
    assert "--audio-format" not in plain
    assert option(mp3, "--audio-format") == "mp3"
    assert option(mp3, "--audio-quality") == "0"  # best variable bit rate
    pinned = engine.build_download_command(DownloadRequest(
        URL, tmp_path, mode=AUDIO, output="mp3",
        streams=(StreamPin("18", None),)))
    assert option(pinned, "--audio-format") == "mp3"
    video_request = engine.build_download_command(
        DownloadRequest(URL, tmp_path, mode=VIDEO, output="mp3"))
    assert "--audio-format" not in video_request


def test_the_expected_name_is_mp3_whatever_the_source_is():
    line = "NAMECHECK|" + json.dumps(
        {"filename": "C:\\V\\n.webm", "ext": "webm", "acodec": "something"})
    assert expected_name(line, AUDIO) is None  # unknown: can't be told
    assert expected_name(line, AUDIO, "mp3") == "n.mp3"
    assert expected_name(line, AUDIO, "opus") == "n.opus"
    assert expected_name(line, VIDEO, "mp3") == "n.webm"
    assert expected_name(line, VIDEO, "mp4") == "n.mp4"
    assert expected_name(line, VIDEO, "mkv") == "n.mkv"


def test_original_audio_is_mp3_when_the_site_has_no_audio_only_file():
    from app.core.session import DownloadSession
    session = DownloadSession(None)
    session.info = COMBINED_ONLY
    assert session.output_audio == "mp3"           # the default
    session.output_audio = "original"
    assert session._output_for(AUDIO) == "mp3"     # nothing else is predictable
    session.output_audio = "opus"
    assert session._output_for(AUDIO) == "opus"    # an explicit choice is kept
    assert session._output_for(VIDEO) == "original"
    session.info = SEPARATE
    session.output_audio = "original"
    assert session._output_for(AUDIO) == "original"
    session.output_video = "mp4"
    assert session._output_for(VIDEO) == "mp4"
    session.output_video = "m4a"                   # doesn't suit a video
    assert session._output_for(VIDEO) == "original"


def test_the_mp3_choice_is_saved_with_the_download(tmp_path):
    from app.core.models import DownloadRecord
    from app.infra.history import HistoryStore
    from app.infra.settings import Settings
    store = HistoryStore(tmp_path / "h.db")
    record = DownloadRecord("video_link", "T", DownloadRequest(
        URL, tmp_path, mode=AUDIO, output="mp3"))
    store.save(record)
    assert store.load()[0].request.audio_mp3 is True
    assert store.load()[0].request.output == "mp3"
    other = DownloadRecord("video_link", "T", DownloadRequest(
        URL + "2", tmp_path, mode=VIDEO, output="mkv"))
    store.save(other)
    assert sorted(r.request.output for r in store.load()) == ["mkv", "mp3"]
    settings = Settings(tmp_path / "s.json")
    assert settings.audio_mp3 is True  # on unless turned off
    settings.audio_mp3 = False
    assert Settings(tmp_path / "s.json").audio_mp3 is False


def test_output_formats_per_type_and_notes():
    from app.core import output
    assert output.formats_for(AUDIO) == ("original", "mp3", "m4a", "opus")
    assert output.formats_for(VIDEO) == ("original", "mp4", "mkv")
    assert output.default_for(AUDIO) == "mp3" and output.default_for(VIDEO) == "original"
    assert output.default_for(AUDIO, "bogus") == "mp3"
    assert output.note(VIDEO, "mp4").startswith("MP4 prefers")
    assert "1080p" in output.note(VIDEO, "mp4")
    assert output.note(VIDEO, "original") == ""
    assert "loses a little" in output.note(AUDIO, "mp3")


def test_video_formats_in_the_command(tools, tmp_path):
    engine = YtDlpEngine(tools)

    def command(**kw):
        return engine.build_download_command(
            DownloadRequest(URL, tmp_path, mode=VIDEO, **kw))
    assert "--merge-output-format" not in command()
    mp4 = command(output="mp4")
    assert option(mp4, "--merge-output-format") == "mp4"
    assert option(mp4, "--remux-video") == "mp4"
    assert option(mp4, "--format-sort") == "vcodec:h264,res,acodec:aac"
    capped = command(output="mp4", max_quality=720)
    assert option(capped, "--format-sort") == "vcodec:h264,res:720,acodec:aac"
    mkv = command(output="mkv", max_quality=720)
    assert option(mkv, "--merge-output-format") == "mkv"
    assert option(mkv, "--format-sort") == "res:720"
    assert "--audio-format" not in mp4
    pinned = command(output="mkv", streams=(StreamPin("1", None), StreamPin("2", None)))
    assert option(pinned, "--remux-video") == "mkv"


def test_audio_formats_in_the_command(tools, tmp_path):
    engine = YtDlpEngine(tools)

    def command(output):
        return engine.build_download_command(
            DownloadRequest(URL, tmp_path, mode=AUDIO, output=output))
    assert "--audio-format" not in command("original")
    for kind in ("m4a", "opus"):
        built = command(kind)
        assert option(built, "--audio-format") == kind
        assert option(built, "--audio-quality") == "192"
    assert option(command("mp3"), "--audio-quality") == "0"


def test_mp4_estimate_prefers_h264():
    from app.core.models import FormatInfo, VideoInfo
    h264 = FormatInfo("1", "mp4", 1080, 30, True, False, 500, vcodec="avc1.640028", acodec="none")
    vp9 = FormatInfo("2", "webm", 1440, 30, True, False, 900, vcodec="vp09", acodec="none")
    aac = FormatInfo("3", "m4a", None, None, False, True, 50, vcodec="none", acodec="mp4a.40.2")
    opus = FormatInfo("4", "webm", None, None, False, True, 40, vcodec="none", acodec="opus")
    info = VideoInfo("id", "T", None, 10, "site", (h264, vp9, aac, opus))
    assert estimate_size(info, VIDEO, None) == 900 + 40  # best video, best audio
    assert estimate_size(info, VIDEO, None, "mp4") == 500 + 50
    assert estimate_size(info, VIDEO, None, "mkv") == 900 + 40


def test_old_saves_know_their_format(tmp_path):
    import json as _json
    from app.infra.pending import _output
    from app.infra.settings import Settings
    assert _output({"audio_mp3": True}) == "mp3"
    assert _output({}) == "original"
    assert _output({"output": "m4a", "audio_mp3": True}) == "m4a"
    path = tmp_path / "s.json"
    path.write_text(_json.dumps({"audio_mp3": False}))
    assert Settings(path).audio_format == "original"
    path.write_text(_json.dumps({}))
    assert Settings(path).audio_format == "mp3" and Settings(path).video_format == "original"
    settings = Settings(path)
    settings.audio_format = "opus"
    settings.video_format = "mkv"
    again = Settings(path)
    assert (again.audio_format, again.video_format) == ("opus", "mkv")
    settings.video_format = "bogus"
    assert Settings(path).video_format == "original"


def test_a_stream_that_does_not_fit_the_container_gives_a_clear_error():
    from app.engine.errors import ErrorKind, classify_download
    for text in ("ERROR: Could not write header for output file #0",
                 "Stream #0:0: Video: theora codec not currently supported in container"):
        assert classify_download(text, text) is ErrorKind.CANT_CONVERT
    assert "Original" in ErrorKind.CANT_CONVERT.value
    # it is one video's problem: it never stops the queue
    from app.core import manager
    assert "CANT_CONVERT" not in manager._QUEUE_ERRORS | manager._SITE_ERRORS


def test_details_show_the_format_and_old_downloads_show_original():
    from app.core.models import DownloadRecord
    from app.core.output import label as describe_format
    old = DownloadRecord("video_link", "T", DownloadRequest(URL, Path("/x")))
    assert describe_format(old.request.output) == "Original"
    new = DownloadRecord("video_link", "T", DownloadRequest(URL, Path("/x"), output="mp4"))
    assert describe_format(new.request.output) == "MP4 (most compatible)"


def test_settings_can_be_reset(tmp_path):
    import json as _json
    from app.infra.settings import Settings
    path = tmp_path / "s.json"
    settings = Settings(path)
    settings.audio_format = "opus"
    settings.gap_seconds = 90
    settings.keep_history = False
    settings.youtube_remember_direct = True
    settings.reset()
    assert _json.loads(path.read_text()) == {}
    again = Settings(path)
    assert again.audio_format == "mp3" and again.keep_history is True
    assert again.youtube_remember_direct is False and again.gap_seconds != 90
    Settings(tmp_path / "new" / "s.json").reset()      # also with no file yet
