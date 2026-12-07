from datetime import datetime
from pathlib import Path

from app.core.models import ConnectionMode
from app.engine.process import ProcessResult
from app.infra import updates
from app.infra.settings import Settings


def test_parse_and_compare():
    assert updates.parse_version("2026.11.23") == (2026, 11, 23)
    assert updates.parse_version("v1.2") == (1, 2)
    assert updates.parse_version("nonsense") == ()
    assert updates.is_newer("2026.12.01", "2026.11.23")
    assert not updates.is_newer("2026.11.23", "2026.11.23")
    assert not updates.is_newer("2026.11.01", "2026.11.23")
    assert not updates.is_newer("", "2026.11.23")


def test_due_rules():
    now = datetime(2026, 12, 7, 9, 0)
    assert updates.is_due(0, "day", now)
    same_day = datetime(2026, 12, 7, 1, 0).timestamp()
    assert not updates.is_due(same_day, "day", now)
    yesterday = datetime(2026, 12, 6, 23, 59).timestamp()
    assert updates.is_due(yesterday, "day", now)
    assert not updates.is_due(yesterday, "week", now)
    assert updates.is_due(datetime(2026, 11, 29).timestamp(), "week", now)
    assert not updates.is_due(datetime(2026, 11, 20).timestamp(), "month", now)
    assert updates.is_due(datetime(2026, 11, 1).timestamp(), "month", now)


class FakeTools:
    """Stands in for yt-dlp.exe: `--version` reports `version`; an update
    command sets it to `after` (or breaks it)."""

    def __init__(self, tools: Path, version="2026.11.23", after="2026.12.01",
                 broken=False):
        self.tools, self.version, self.after, self.broken = tools, version, after, broken
        self.commands = []
        (tools / "yt-dlp.exe").write_text(version)

    def __call__(self, command, timeout=None, stop=None):
        self.commands.append(command)
        exe = Path(command[0])
        if "--update-to" in command:
            exe.write_text("BROKEN" if self.broken else self.after)
            return ProcessResult(0, "", "")
        text = exe.read_text()
        if text == "BROKEN":
            return ProcessResult(1, "", "bad")
        return ProcessResult(0, text + "\n", "")


def test_update_makes_backup_and_updates(tmp_path):
    fake = FakeTools(tmp_path)
    r = updates.update_ytdlp(tmp_path, "2026.12.01", ConnectionMode.SYSTEM_PROXY, fake)
    assert r.ok
    assert updates.backup_version(tmp_path) == "2026.11.23"
    assert "--proxy=" not in fake.commands[1]
    assert "stable@2026.12.01" in fake.commands[1]


def test_update_direct_passes_empty_proxy(tmp_path):
    fake = FakeTools(tmp_path)
    updates.update_ytdlp(tmp_path, "2026.12.01", ConnectionMode.DIRECT, fake)
    assert "--proxy=" in fake.commands[1]


def test_broken_update_is_put_back(tmp_path):
    fake = FakeTools(tmp_path, broken=True)
    r = updates.update_ytdlp(tmp_path, "2026.12.01", ConnectionMode.SYSTEM_PROXY, fake)
    assert not r.ok
    assert (tmp_path / "yt-dlp.exe").read_text() == "2026.11.23"


def test_update_that_changes_nothing_fails(tmp_path):
    fake = FakeTools(tmp_path, after="2026.11.23")
    r = updates.update_ytdlp(tmp_path, "2026.12.01", ConnectionMode.SYSTEM_PROXY, fake)
    assert not r.ok


def test_restore(tmp_path):
    fake = FakeTools(tmp_path)
    updates.update_ytdlp(tmp_path, "2026.12.01", ConnectionMode.SYSTEM_PROXY, fake)
    r = updates.restore_backup(tmp_path, fake)
    assert r.ok and (tmp_path / "yt-dlp.exe").read_text() == "2026.11.23"
    assert not updates.restore_backup(tmp_path / "none", fake).ok


def test_only_one_backup_kept(tmp_path):
    fake = FakeTools(tmp_path)
    updates.update_ytdlp(tmp_path, "2026.12.01", ConnectionMode.SYSTEM_PROXY, fake)
    fake.after = "2026.12.05"
    updates.update_ytdlp(tmp_path, "2026.12.05", ConnectionMode.SYSTEM_PROXY, fake)
    assert list((tmp_path / "backup").glob("*.exe")) == [
        tmp_path / "backup" / "yt-dlp-2026.12.01.exe"]


def test_tool_versions(tmp_path):
    def runner(command, timeout=None, stop=None):
        name = Path(command[0]).name
        out = {"yt-dlp.exe": "2026.11.23\n",
               "ffmpeg.exe": "ffmpeg version 7.1 Copyright\n",
               "deno.exe": "deno 2.9.8 (stable)\n"}.get(name)
        if out is None:
            raise OSError
        return ProcessResult(0, out, "")
    found = updates.tool_versions(tmp_path, runner)
    assert found == {"yt-dlp": "2026.11.23", "ffmpeg": "7.1", "deno": "2.9.8"}


def test_settings_keys(tmp_path):
    s = Settings(tmp_path / "s.json")
    assert (s.auto_update_check, s.update_gap, s.update_direct,
            s.last_update_check, s.known_update) == (False, "day", False, 0.0, "")
    s.auto_update_check = True
    s.update_gap = "bogus"
    s.known_update = "2026.12.01"
    s2 = Settings(tmp_path / "s.json")
    assert s2.auto_update_check and s2.update_gap == "day"
    assert s2.known_update == "2026.12.01"


def test_restore_offered_only_when_backup_is_older(tmp_path):
    fake = FakeTools(tmp_path)
    assert updates.restorable(tmp_path, "2026.11.23") is None
    updates.update_ytdlp(tmp_path, "2026.12.01", ConnectionMode.SYSTEM_PROXY, fake)
    assert updates.restorable(tmp_path, "2026.12.01") == "2026.11.23"
    updates.restore_backup(tmp_path, fake)
    assert updates.restorable(tmp_path, "2026.11.23") is None


def test_timeout_message(tmp_path):
    fake = FakeTools(tmp_path)
    class TimeoutExpired(Exception):
        pass
    def runner(command, timeout=None, stop=None):
        if "--update-to" in command:
            raise TimeoutExpired()
        return fake(command, timeout, stop)
    r = updates.update_ytdlp(tmp_path, "2026.12.01", ConnectionMode.SYSTEM_PROXY, runner)
    assert not r.ok and "too long" in r.message
