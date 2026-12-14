"""Start with Windows: one value in the person's own Run key (no admin rights).
The value holds the full path of the installed exe and --autostart, which tells
the app that Windows started it (it then opens in the tray, not as a window).
Only the installed app writes it. No Qt code."""

import logging
import sys
from pathlib import Path
from typing import Protocol

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "VideoDownloader"
FLAG = "--autostart"


class RunValue(Protocol):
    """Where the value lives (the registry in the app, a fake in the tests)."""

    def get(self) -> str | None: ...
    def set(self, command: str) -> None: ...
    def delete(self) -> None: ...


class WindowsRunValue:
    def get(self) -> str | None:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                value, _kind = winreg.QueryValueEx(key, VALUE_NAME)
            return str(value)
        except OSError:
            return None

    def set(self, command: str) -> None:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)

    def delete(self) -> None:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, VALUE_NAME)
        except OSError:
            pass


def command_for(exe: Path) -> str:
    return f'"{exe}" {FLAG}'


def started_by_windows(argv: list[str]) -> bool:
    return FLAG in argv[1:]


def is_enabled(registry: RunValue) -> bool:
    return registry.get() is not None


def apply(registry: RunValue, exe: Path, enabled: bool) -> bool:
    """Make the Run value match the setting. When on, a value that points
    somewhere else (the app was moved) is rewritten. True if it changed."""
    current = registry.get()
    if enabled:
        wanted = command_for(exe)
        if current == wanted:
            return False
        registry.set(wanted)
        log.info("Start with Windows: entry written")
        return True
    if current is None:
        return False
    registry.delete()
    log.info("Start with Windows: entry removed")
    return True


def available() -> bool:
    """Only the installed app on Windows writes the entry."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))
