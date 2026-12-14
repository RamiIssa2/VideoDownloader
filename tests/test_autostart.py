from pathlib import Path

from app.infra import autostart as a
from app.infra.settings import Settings


class FakeRun:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, command):
        self.value = command

    def delete(self):
        self.value = None


EXE = Path(r"C:\Apps\Video Downloader\VideoDownloader.exe")


def test_the_command_is_quoted_and_carries_the_flag():
    assert a.command_for(EXE) == f'"{EXE}" --autostart'


def test_turning_it_on_and_off():
    reg = FakeRun()
    assert a.apply(reg, EXE, True) and a.is_enabled(reg)
    assert not a.apply(reg, EXE, True)              # already right: nothing to do
    assert a.apply(reg, EXE, False) and not a.is_enabled(reg)
    assert not a.apply(reg, EXE, False)


def test_a_moved_app_rewrites_the_entry():
    reg = FakeRun(a.command_for(Path(r"D:\Old\VideoDownloader.exe")))
    assert a.apply(reg, EXE, True)
    assert reg.value == a.command_for(EXE)


def test_started_by_windows_is_known_from_the_flag():
    assert a.started_by_windows(["VideoDownloader.exe", "--autostart"])
    assert not a.started_by_windows(["VideoDownloader.exe"])
    assert not a.started_by_windows(["--autostart"])       # the first item is the program


def test_the_setting_is_off_by_default_and_reset(tmp_path):
    s = Settings(tmp_path / "s.json")
    assert s.start_with_windows is False
    s.start_with_windows = True
    assert Settings(tmp_path / "s.json").start_with_windows is True
    s.reset()
    assert s.start_with_windows is False
