"""Where the app keeps its files.

Two situations: running from the project (PyCharm, the terminal) and running
as the installed app (a PyInstaller build, where `sys.frozen` is set).

- tools: always beside the program (the project folder, or the install
  folder), because the yt-dlp updater writes there.
- logs: in the project folder while developing; in the user's data folder when
  installed, so an update or reinstall never touches them.
- settings, history: the user's data folder (see settings.default_settings_file).
"""

import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# The folder that holds the program: the install folder when packaged.
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else PROJECT_ROOT
ASSETS_DIR = Path(__file__).resolve().parents[1] / "ui" / "assets"


def user_data_dir() -> Path:
    """Settings, history and (installed) logs. Never replaced by an update."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".config"
    return root / "VideoDownloader"


# Developers can point this at another folder, e.g. an empty one to try the
# first-start download (set the environment variable VIDEODOWNLOADER_TOOLS_DIR).
TOOLS_DIR = Path(os.environ.get("VIDEODOWNLOADER_TOOLS_DIR") or APP_DIR / "tools")
LOGS_DIR = user_data_dir() / "logs" if FROZEN else PROJECT_ROOT / "logs"
