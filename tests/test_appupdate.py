import hashlib
import json
import threading
import urllib.error
from pathlib import Path

import pytest

from app.core.models import ConnectionMode
from app.infra import appupdate as au
from app.infra import toolsetup as ts

REPO = "Owner/Repo"
BASE = f"https://github.com/{REPO}/releases/download/v0.9/"
SETUP = b"S" * 4000
NO_SLEEP = lambda _s: None


class Response:
    def __init__(self, body, status=200, headers=None):
        self._body, self.status, self.headers, self._pos = body, status, headers or {}, 0

    def read(self, n):
        chunk = self._body[self._pos:self._pos + n]
        self._pos += len(chunk)
        return chunk

    def close(self):
        pass


class Net:
    def __init__(self, files):
        self.files, self.calls = files, []

    def __call__(self, url, start=0):
        self.calls.append((url, start))
        if url not in self.files:
            raise urllib.error.HTTPError(url, 404, "no", {}, None)
        body = self.files[url]
        if start:
            return Response(body[start:], 206, {
                "Content-Range": f"bytes {start}-{len(body) - 1}/{len(body)}"})
        return Response(body, 200, {"Content-Length": str(len(body))})


def release_json(tag="v0.9", assets=None, body=None):
    name = f"VideoDownloader-Setup-{tag.lstrip('v')}.exe"
    base = f"https://github.com/{REPO}/releases/download/{tag}/"
    assets = assets if assets is not None else [
        {"name": name, "browser_download_url": base + name, "size": len(SETUP)},
        {"name": name + ".sha256", "browser_download_url": base + name + ".sha256"},
    ]
    data = {"tag_name": tag, "html_url": "https://example.test/r", "assets": assets}
    if body is not None:
        data["body"] = body
    return json.dumps(data).encode()


def net(tag="v0.9", assets=None, digest=None, body=None):
    api = f"https://api.github.com/repos/{REPO}/releases/latest"
    ver = tag.lstrip("v")
    base = f"https://github.com/{REPO}/releases/download/{tag}/"
    digest = digest or hashlib.sha256(SETUP).hexdigest()
    return Net({
        api: release_json(tag, assets, body),
        base + f"VideoDownloader-Setup-{ver}.exe": SETUP,
        base + f"VideoDownloader-Setup-{ver}.exe.sha256":
            f"{digest}  VideoDownloader-Setup-{ver}.exe\r\n".encode(),
    })


def fetch(n):
    return au.fetch_latest_release(ConnectionMode.SYSTEM_PROXY, REPO, n)


def test_latest_release_is_read():
    r = fetch(net())
    assert r.version == "0.9" and r.size == len(SETUP)
    assert r.setup_url.endswith("VideoDownloader-Setup-0.9.exe")
    assert au.is_newer_than(r, "0.8") and not au.is_newer_than(r, "0.9")
    assert not au.is_newer_than(r, "1.0")


def test_tag_without_v_and_longer_versions():
    r = fetch(net(tag="0.9.1"))
    assert r.version == "0.9.1" and au.is_newer_than(r, "0.9")


def test_no_release_yet_has_its_own_message():
    with pytest.raises(au.AppUpdateError, match="No release"):
        fetch(Net({}))


def test_release_without_installer_is_reported():
    with pytest.raises(au.AppUpdateError, match="no installer"):
        fetch(net(assets=[]))


def test_assets_from_another_place_are_refused():
    assets = [
        {"name": "VideoDownloader-Setup-0.9.exe",
         "browser_download_url": "https://evil.test/VideoDownloader-Setup-0.9.exe"},
        {"name": "VideoDownloader-Setup-0.9.exe.sha256",
         "browser_download_url": "https://evil.test/x.sha256"},
    ]
    with pytest.raises(au.AppUpdateError, match="official"):
        fetch(net(assets=assets))


def test_garbage_answers_are_not_understood():
    n = Net({f"https://api.github.com/repos/{REPO}/releases/latest": b'{"tag_name": "x"}'})
    with pytest.raises(au.AppUpdateError):
        fetch(n)


def test_download_checks_the_hash_and_reuses_a_good_file(tmp_path):
    n = net()
    release = fetch(n)
    seen = []
    path = au.download_setup(release, tmp_path, ConnectionMode.SYSTEM_PROXY,
                             lambda d, t: seen.append((d, t)), threading.Event(),
                             n, NO_SLEEP)
    assert path.read_bytes() == SETUP and seen
    calls = len(n.calls)
    again = au.download_setup(release, tmp_path, ConnectionMode.SYSTEM_PROXY,
                              lambda d, t: None, threading.Event(), n, NO_SLEEP)
    assert again == path
    assert not any(u.endswith("0.9.exe") for u, _ in n.calls[calls:])   # not fetched again


def test_wrong_checksum_is_refused(tmp_path):
    n = net(digest="0" * 64)
    release = fetch(n)
    with pytest.raises(au.AppUpdateError, match="checksum"):
        au.download_setup(release, tmp_path, ConnectionMode.SYSTEM_PROXY,
                          lambda d, t: None, threading.Event(), n, NO_SLEEP)
    assert not (tmp_path / "VideoDownloader-Setup-0.9.exe").exists()


def test_stop_is_passed_on(tmp_path):
    n = net()
    release = fetch(n)
    stop = threading.Event()
    stop.set()
    with pytest.raises(ts.Cancelled):
        au.download_setup(release, tmp_path, ConnectionMode.SYSTEM_PROXY,
                          lambda d, t: None, stop, n, NO_SLEEP)


def test_old_installers_are_cleaned_up(tmp_path):
    for name in ("VideoDownloader-Setup-0.8.exe", "VideoDownloader-Setup-0.9.exe",
                 "VideoDownloader-Setup-1.0.exe", "VideoDownloader-Setup-0.8.exe.part",
                 "other.txt"):
        (tmp_path / name).write_text("x")
    au.cleanup_old(tmp_path, "0.9")
    left = sorted(p.name for p in tmp_path.iterdir())
    assert left == ["VideoDownloader-Setup-1.0.exe", "other.txt"]


def test_installer_is_started_silently_with_relaunch():
    started = []
    au.start_installer(Path("C:/x/VideoDownloader-Setup-0.9.exe"),
                       lambda cmd, **kw: started.append((cmd, kw)))
    cmd, kw = started[0]
    assert cmd[0].endswith("VideoDownloader-Setup-0.9.exe")
    assert "/LAUNCH=1" in cmd and "/SILENT" in cmd and "/CLOSEAPPLICATIONS" in cmd
    assert kw["close_fds"] is True


def test_settings_remember_the_known_app_update(tmp_path):
    from app.infra.settings import Settings
    s = Settings(tmp_path / "s.json")
    assert s.known_app_update == ""
    s.known_app_update = "0.9"
    assert Settings(tmp_path / "s.json").known_app_update == "0.9"
    s.reset()
    assert s.known_app_update == ""


def test_release_notes_are_kept_as_plain_short_text():
    assert fetch(net(body="- one\r\n- two\r\n")).notes == "- one\n- two"
    assert fetch(net()).notes == ""
    long = fetch(net(body="x" * 10000)).notes
    assert len(long) < 3200 and "Shortened" in long
