"""Tool versions, minimum versions, Update tools, Restore tools."""

import json
import threading

from app.core.models import ConnectionMode
from app.engine.process import ProcessResult
from app.infra import tool_sources as src
from app.infra import toolsetup as ts
from app.infra import toolupdate as tu
from tests.test_toolsetup import NO_SLEEP, Server, world


def fake_runner(command, timeout=30):
    """Runs nothing: the version depends on what the file contains."""
    path, flag = command[0], command[1]
    data = open(path, "rb").read() if __import__("os").path.exists(path) else b""
    old = data.startswith(b"OLD")
    if path.endswith("ffmpeg.exe"):
        text = ("ffmpeg version n8.0.1-5-gabc-2026 Copyright"
                if old else "ffmpeg version n9.1-34-g0cad07-20261211 Copyright")
        return ProcessResult(0, text + "\nbuilt with gcc\n", "")
    if path.endswith("deno.exe"):
        return ProcessResult(0, "deno 1.46.3 (stable)\n" if old else "deno 2.9.9 (stable)\n", "")
    if path.endswith("yt-dlp.exe"):
        return ProcessResult(0, "2026.11.23\n", "")
    return ProcessResult(1, "", "")


def install_old(tmp_path):
    """An older installation: ffmpeg 8.0.1 with its own dll, deno 1.46.3."""
    for name, data in (("yt-dlp.exe", b"Y"), ("ffmpeg.exe", b"OLDF"),
                       ("ffprobe.exe", b"OLDP"), ("avcodec-61.dll", b"OLDC"),
                       ("deno.exe", b"OLDD")):
        (tmp_path / name).write_bytes(data)


def test_versions_are_shown_as_x_y_z():
    assert tu.unify("ffmpeg", "n9.1-34-g0cad0744d7-20261211") == "9.1.0"
    assert tu.unify("ffmpeg", "n7.1.2") == "7.1.2"
    assert tu.unify("deno", "2.9.9") == "2.9.9"
    assert tu.unify("ffmpeg", "N-12345-gabc") == "N-12345-gabc"     # a development build
    assert tu.unify("yt-dlp", "2026.11.23") == "2026.11.23"
    assert tu.unify("deno", None) is None
    assert tu.as_tuple("9.1.0") == (9, 1, 0) and tu.as_tuple("N-1-g") == ()


def test_installed_versions_are_read_from_the_programs(tmp_path):
    install_old(tmp_path)
    assert tu.installed_versions(tmp_path, fake_runner) == {
        "yt-dlp": "2026.11.23", "ffmpeg": "8.0.1", "deno": "1.46.3"}


def test_a_tool_below_the_minimum_is_found():
    assert tu.too_old({"ffmpeg": "5.1.2", "deno": "2.9.9"}) == ["ffmpeg"]
    assert tu.too_old({"ffmpeg": "9.1.0", "deno": "1.46.3"}) == ["deno"]
    assert tu.too_old({"ffmpeg": "N-12-gabc", "deno": None}) == []      # unknown: not judged
    assert tu.too_old({"ffmpeg": "6.0.0", "deno": "2.0.0"}) == []


def test_the_check_lists_newer_and_too_old_tools(tmp_path):
    install_old(tmp_path)
    server = world()
    server.files["https://api.github.com/repos/denoland/deno/releases/latest"] = \
        json.dumps({"tag_name": "v2.9.9"}).encode()
    report = tu.check_for_updates(tmp_path, server, fake_runner)
    assert report.latest == {"ffmpeg": "9.1.0", "deno": "2.9.9"}
    assert report.newer == ["ffmpeg", "deno"] and report.too_old == ["deno"]
    assert report.to_update == ["deno", "ffmpeg"] and not report.lookup_failed


def test_up_to_date_tools_need_nothing(tmp_path):
    ts_result = ts.get_tools(ts.COMPONENTS, tmp_path, ConnectionMode.SYSTEM_PROXY,
                             lambda *a: None, threading.Event(), world(), NO_SLEEP)
    assert ts_result.ok
    server = world()
    server.files[src.DENO_RELEASE_API] = json.dumps({"tag_name": "v2.9.9"}).encode()
    report = tu.check_for_updates(tmp_path, server, fake_runner)
    assert report.to_update == []


def test_a_failed_lookup_is_reported_but_the_local_result_stays(tmp_path):
    install_old(tmp_path)
    report = tu.check_for_updates(tmp_path, Server({}), fake_runner)
    assert report.lookup_failed and report.too_old == ["deno"]
    assert report.to_update == ["deno"]


def update(tmp_path, components=("ffmpeg", "deno"), server=None):
    server = server or world()
    server.files[src.DENO_RELEASE_API] = json.dumps({"tag_name": "v2.9.9"}).encode()
    return tu.update_tools(components, tmp_path, ConnectionMode.SYSTEM_PROXY,
                           lambda *a: None, threading.Event(), server, NO_SLEEP,
                           fake_runner)


def test_update_replaces_the_tools_and_keeps_a_backup(tmp_path):
    install_old(tmp_path)
    result = update(tmp_path)
    assert result.ok, result.message
    assert "ffmpeg 8.0.1 → 9.1.0" in result.message and "deno 1.46.3 → 2.9.9" in result.message
    assert (tmp_path / "ffmpeg.exe").read_bytes() == b"F" * 2000
    assert (tmp_path / "avcodec-62.dll").exists()
    assert not (tmp_path / "avcodec-61.dll").exists()           # the old library is gone
    assert ts.backups(tmp_path) == {"ffmpeg": "8.0.1", "deno": "1.46.3"}
    assert (tmp_path / "backup" / "ffmpeg" / "avcodec-61.dll").exists()
    assert (tmp_path / "yt-dlp.exe").read_bytes() == b"Y"       # yt-dlp is not touched


def test_restore_puts_the_old_tools_back(tmp_path):
    install_old(tmp_path)
    update(tmp_path)
    result = tu.restore_tools(tmp_path, fake_runner)
    assert result.ok and "ffmpeg 8.0.1" in result.message and "deno 1.46.3" in result.message
    assert (tmp_path / "ffmpeg.exe").read_bytes() == b"OLDF"
    assert (tmp_path / "avcodec-61.dll").exists() and not (tmp_path / "avcodec-62.dll").exists()
    assert ts.backups(tmp_path) == {}
    assert ts.problems(ts.check_tools(tmp_path, deep=True)) == []
    assert not tu.restore_tools(tmp_path, fake_runner).ok       # nothing left to restore


def test_a_new_tool_that_does_not_run_is_replaced_by_the_old_one(tmp_path):
    install_old(tmp_path)

    def broken(command, timeout=30):
        if command[0].endswith("deno.exe") and open(command[0], "rb").read() != b"OLDD":
            return ProcessResult(1, "", "boom")
        return fake_runner(command, timeout)

    server = world()
    server.files[src.DENO_RELEASE_API] = json.dumps({"tag_name": "v2.9.9"}).encode()
    result = tu.update_tools(["deno"], tmp_path, ConnectionMode.SYSTEM_PROXY,
                             lambda *a: None, threading.Event(), server, NO_SLEEP, broken)
    assert not result.ok and "didn't run" in result.message
    assert (tmp_path / "deno.exe").read_bytes() == b"OLDD"


def test_a_failed_download_leaves_the_old_tools_untouched(tmp_path):
    install_old(tmp_path)
    server = world()
    del server.files[src.DENO_URL]                  # deno's download is gone
    result = update(tmp_path, ("deno",), server)
    assert not result.ok
    assert (tmp_path / "deno.exe").read_bytes() == b"OLDD" and ts.backups(tmp_path) == {}


def test_the_backup_is_undone_when_a_file_is_in_use(tmp_path, monkeypatch):
    install_old(tmp_path)
    real = ts.shutil.move

    def locked(source, target):
        if str(source).endswith("ffprobe.exe"):
            raise PermissionError("in use")
        return real(source, target)

    monkeypatch.setattr(ts.shutil, "move", locked)
    result = update(tmp_path, ("ffmpeg",))
    assert not result.ok and "in use" in result.message
    assert (tmp_path / "ffmpeg.exe").read_bytes() == b"OLDF"     # moved back
    assert ts.backups(tmp_path) == {}
