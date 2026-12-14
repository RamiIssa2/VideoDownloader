import hashlib
import io
import json
import threading
import urllib.error
import zipfile

import pytest

from app.core.models import ConnectionMode
from app.infra import tool_sources as src
from app.infra import toolsetup as ts

NO_SLEEP = lambda _s: None


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_zip(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buffer.getvalue()


class Response:
    def __init__(self, body, status=200, headers=None, cut_at=None):
        self._body, self.status, self.headers = body, status, headers or {}
        self._pos, self._cut = 0, cut_at

    def read(self, n):
        if self._cut is not None and self._pos >= self._cut:
            raise OSError("connection reset")
        end = self._pos + n if self._cut is None else min(self._pos + n, self._cut)
        chunk = self._body[self._pos:end]
        self._pos = end
        return chunk

    def close(self):
        pass


class Server:
    """A fake of the network: {url: bytes}, with Range support."""

    def __init__(self, files, cut_first=None, ignore_range=False):
        self.files, self.cut_first = files, cut_first
        self.ignore_range, self.calls = ignore_range, []

    def __call__(self, url, start=0):
        self.calls.append((url, start))
        if url not in self.files:
            raise urllib.error.HTTPError(url, 404, "no", {}, None)
        body = self.files[url]
        cut = None
        if (self.cut_first is not None and url == src.YTDLP_URL
                and [u for u, _ in self.calls].count(url) == 1):
            cut = self.cut_first
        if start and not self.ignore_range:
            if start >= len(body):
                raise urllib.error.HTTPError(url, 416, "range", {}, None)
            return Response(body[start:], 206, {
                "Content-Range": f"bytes {start}-{len(body) - 1}/{len(body)}"}, cut)
        return Response(body, 200, {"Content-Length": str(len(body))}, cut)


def world():
    ytdlp = b"Y" * 5000
    deno_zip = make_zip({"deno.exe": b"D" * 3000})
    ffmpeg_zip = make_zip({
        "ffmpeg-n9.1-latest-win64-lgpl-shared-9.1/bin/ffmpeg.exe": b"F" * 2000,
        "ffmpeg-n9.1-latest-win64-lgpl-shared-9.1/bin/ffprobe.exe": b"P" * 2000,
        "ffmpeg-n9.1-latest-win64-lgpl-shared-9.1/bin/avcodec-62.dll": b"C" * 4000,
        "ffmpeg-n9.1-latest-win64-lgpl-shared-9.1/bin/ffplay.exe": b"L" * 100,
        "ffmpeg-n9.1-latest-win64-lgpl-shared-9.1/doc/readme.txt": b"doc",
        "../evil.txt": b"x",
    })
    name = "ffmpeg-n9.1-latest-win64-lgpl-shared-9.1.zip"
    old = "ffmpeg-n8.1-latest-win64-lgpl-shared-8.1.zip"
    base = "https://example.test/"
    release = {"assets": [
        {"name": name, "browser_download_url": base + name, "size": len(ffmpeg_zip)},
        {"name": old, "browser_download_url": base + old, "size": 1},
        {"name": "ffmpeg-master-latest-win64-lgpl-shared.zip",
         "browser_download_url": base + "m.zip", "size": 1},
        {"name": "checksums.sha256", "browser_download_url": base + "checksums.sha256"},
    ]}
    return Server({
        src.YTDLP_URL: ytdlp,
        src.YTDLP_SUMS_URL: f"{sha(ytdlp)}  yt-dlp.exe\n{'0' * 64}  other\n".encode(),
        src.DENO_URL: deno_zip,
        src.DENO_SUM_URL: f"{sha(deno_zip)}  {src.DENO_NAME}\n".encode(),
        src.FFMPEG_RELEASE_API: json.dumps(release).encode(),
        base + "checksums.sha256": f"{sha(ffmpeg_zip)} *{name}\n".encode(),
        base + name: ffmpeg_zip,
    })


def run(tmp_path, server, components=ts.COMPONENTS, cancelled=None):
    seen = []
    result = ts.get_tools(components, tmp_path, ConnectionMode.SYSTEM_PROXY,
                          lambda c, d, t: seen.append((c, d, t)),
                          cancelled or threading.Event(), server, NO_SLEEP)
    return result, seen


# ----- checksum files -----

def test_find_hash_by_name_star_and_single():
    h = "a" * 64
    assert ts.find_hash(f"{h}  yt-dlp.exe\n{'b' * 64}  x", "yt-dlp.exe") == h
    assert ts.find_hash(f"{h} *file.zip", "file.zip") == h
    assert ts.find_hash(f"{h}\n", "whatever.zip") == h
    assert ts.find_hash(f"{h}  a\n{'b' * 64}  b", "c") is None
    assert ts.find_hash("not a hash", "a") is None
    assert ts.find_hash(f"SHA256 (deno.zip) = {h.upper()}\n", "deno.zip") == h
    assert ts.find_hash(f"{h}  a\n{'b' * 64}  b", "c") is None


# ----- checking -----

def test_empty_folder_is_all_missing(tmp_path):
    assert ts.check_tools(tmp_path) == {c: ts.MISSING for c in ts.COMPONENTS}
    assert ts.problems(ts.check_tools(tmp_path)) == list(ts.COMPONENTS)


def test_developer_folder_without_manifest_is_fine(tmp_path):
    for exe in ("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe"):
        (tmp_path / exe).write_bytes(b"x")
    assert ts.problems(ts.check_tools(tmp_path)) == []


def test_get_everything_then_check_is_ok(tmp_path):
    result, seen = run(tmp_path, world())
    assert result.ok and result.done == ts.COMPONENTS
    assert ts.problems(ts.check_tools(tmp_path, deep=True)) == []
    assert (tmp_path / "avcodec-62.dll").read_bytes() == b"C" * 4000
    assert not (tmp_path / "ffplay.exe").exists()
    assert not (tmp_path.parent / "evil.txt").exists()
    assert not (tmp_path / "_download").exists()
    assert seen and seen[-1][2] == -1
    manifest = ts.read_manifest(tmp_path)["components"]
    assert manifest["ffmpeg"]["version"] == "9.1.0"          # newest, not 8.1 or master
    assert "ffmpeg.exe" in manifest["ffmpeg"]["files"]


def test_cut_off_or_removed_file_is_noticed(tmp_path):
    run(tmp_path, world())
    (tmp_path / "deno.exe").write_bytes(b"short")
    (tmp_path / "avcodec-62.dll").unlink()
    status = ts.check_tools(tmp_path)
    assert status["deno"] == ts.DAMAGED and status["ffmpeg"] == ts.DAMAGED
    assert status["yt-dlp"] == ts.OK
    (tmp_path / "ffmpeg.exe").unlink()
    assert ts.check_tools(tmp_path)["ffmpeg"] == ts.MISSING


def test_same_size_change_needs_the_deep_check(tmp_path):
    run(tmp_path, world())
    (tmp_path / "deno.exe").write_bytes(b"Z" * 3000)
    assert ts.check_tools(tmp_path)["deno"] == ts.OK
    assert ts.check_tools(tmp_path, deep=True)["deno"] == ts.DAMAGED


def test_updated_ytdlp_is_not_damaged(tmp_path):
    run(tmp_path, world())
    (tmp_path / "yt-dlp.exe").write_bytes(b"a newer and bigger yt-dlp" * 100)
    assert ts.check_tools(tmp_path, deep=True)["yt-dlp"] == ts.OK
    (tmp_path / "yt-dlp.exe").write_bytes(b"")
    assert ts.check_tools(tmp_path)["yt-dlp"] == ts.DAMAGED


def test_repair_gets_only_what_is_needed(tmp_path):
    run(tmp_path, world())
    (tmp_path / "deno.exe").unlink()
    server = world()
    result, _ = run(tmp_path, server, ["deno"])
    assert result.ok and result.done == ("deno",)
    assert all("deno" in url for url, _ in server.calls)


# ----- downloading -----

def test_checksum_mismatch_is_refused(tmp_path):
    server = world()
    server.files[src.YTDLP_URL] = b"tampered" * 100
    result, _ = run(tmp_path, server, ["yt-dlp"])
    assert not result.ok and "checksum" in result.message
    assert not (tmp_path / "yt-dlp.exe").exists()


def test_dropped_connection_continues_where_it_stopped(tmp_path):
    server = world()
    server.cut_first = 2000
    result, _ = run(tmp_path, server, ["yt-dlp"])
    assert result.ok
    assert (tmp_path / "yt-dlp.exe").read_bytes() == b"Y" * 5000
    starts = [s for u, s in server.calls if u == src.YTDLP_URL]
    assert starts == [0, 2000]


def test_server_that_ignores_range_restarts_cleanly(tmp_path):
    server = world()
    server.cut_first = 2000
    server.ignore_range = True
    result, _ = run(tmp_path, server, ["yt-dlp"])
    assert result.ok and (tmp_path / "yt-dlp.exe").read_bytes() == b"Y" * 5000


def test_stop_keeps_the_part_and_the_next_try_continues(tmp_path, monkeypatch):
    monkeypatch.setattr(ts, "CHUNK", 500)
    stop = threading.Event()
    server = world()

    def progress_stop(c, d, t):
        if d >= 1000:
            stop.set()

    result = ts.get_tools(["yt-dlp"], tmp_path, ConnectionMode.SYSTEM_PROXY,
                          progress_stop, stop, server, NO_SLEEP)
    assert not result.ok and "continue" in result.message
    part = tmp_path / "_download" / "yt-dlp.exe.part"
    assert part.exists() and 0 < part.stat().st_size < 5000
    kept = part.stat().st_size
    result, _ = run(tmp_path, server, ["yt-dlp"])
    assert result.ok
    assert (kept in [s for u, s in server.calls if u == src.YTDLP_URL])


def test_unreachable_page_gives_a_plain_message(tmp_path):
    result, _ = run(tmp_path, Server({}), ["yt-dlp"])
    assert not result.ok and "reached" in result.message


def test_no_ffmpeg_on_the_page_is_reported(tmp_path):
    server = world()
    server.files[src.FFMPEG_RELEASE_API] = json.dumps({"assets": []}).encode()
    result, _ = run(tmp_path, server, ["ffmpeg"])
    assert not result.ok and "ffmpeg" in result.message


def test_zip_without_the_programs_is_refused(tmp_path):
    server = world()
    bad = make_zip({"readme.txt": b"hi"})
    server.files[src.DENO_URL] = bad
    server.files[src.DENO_SUM_URL] = f"{sha(bad)}  {src.DENO_NAME}".encode()
    result, _ = run(tmp_path, server, ["deno"])
    assert not result.ok and "expected files" in result.message


def test_only_https_is_used(tmp_path):
    opener = ts.make_opener(ConnectionMode.DIRECT)
    with pytest.raises(ts.ToolError):
        opener("http://example.test/file", 0)
