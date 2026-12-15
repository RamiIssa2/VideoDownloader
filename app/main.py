"""Application entry point. Run from the project root: python -m app.main"""

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import QApplication

from app import i18n
from app.core.manager import DownloadManager
from app.engine.ytdlp import YtDlpEngine
from app.infra import autostart
from app.infra.history import HistoryStore
from app.infra.logging_setup import set_detailed_logging, setup_logging
from app.infra.pending import PendingStore
from app.infra.seen_playlists import SeenPlaylists
from app.infra.paths import LOGS_DIR, TOOLS_DIR
from app.infra.settings import Settings, default_settings_file
from app.ui.app_icon import app_icon
from app.ui.main_window import MainWindow
from app.ui.single_instance import InstanceListener, ask_running_copy_to_show
from app.ui.theme import apply_theme
from app.ui.translator import DictTranslator


def _log_unexpected_error(kind, value, traceback) -> None:
    logging.getLogger("app").critical(
        "Unhandled error", exc_info=(kind, value, traceback))
    if sys.stderr is not None:          # the packaged app has no console
        sys.__excepthook__(kind, value, traceback)


def _own_taskbar_identity() -> None:
    """Without this, Windows may group the window under Python's icon."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "VideoDownloader.App")
    except (AttributeError, OSError):
        pass


def main() -> int:
    """Create the Qt application, show the main window and run until closed."""
    setup_logging(LOGS_DIR)
    sys.excepthook = _log_unexpected_error

    _own_taskbar_identity()
    app = QApplication(sys.argv)
    app.setApplicationName("Video Downloader")
    app.setWindowIcon(app_icon())
    if ask_running_copy_to_show():      # already running: it shows its window
        return 0
    settings_file = default_settings_file()
    settings = Settings(settings_file)
    i18n.set_language(settings.language)
    translator = DictTranslator()          # texts written as self.tr("...")
    app.installTranslator(translator)
    apply_theme(app, settings.theme, settings.text_size)
    engine = YtDlpEngine(TOOLS_DIR)
    engine.rate_limit_kb = settings.speed_limit
    set_detailed_logging(settings.detailed_logs)
    manager = DownloadManager(
        engine, HistoryStore(settings_file.with_name("downloads.db")), settings)
    # Also takes over the unfinished download saved by the previous version.
    manager.load(PendingStore(settings_file.with_name("pending.json")))
    manager.seen_playlists = SeenPlaylists(settings_file.with_name("playlists.json"))
    window = MainWindow(engine, settings, manager)
    if autostart.available():
        try:            # keeps the entry right after a move, and removes a stale one
            autostart.apply(autostart.WindowsRunValue(), Path(sys.executable),
                            settings.start_with_windows)
        except OSError:
            logging.getLogger(__name__).warning(
                "Start with Windows could not be checked", exc_info=True)
    listener = InstanceListener()      # a second start asks this window to show
    listener.show_requested.connect(window.restore_from_tray)
    if not (autostart.started_by_windows(sys.argv) and window.start_in_tray()):
        window.show()

    code = app.exec()
    if window.restart_pending:             # a language change: start again
        listener.close()                   # so the new copy doesn't find this one
        if getattr(sys, "frozen", False):
            QProcess.startDetached(sys.executable, [])
        else:
            QProcess.startDetached(sys.executable, ["-m", "app.main"])
    return code


if __name__ == "__main__":
    sys.exit(main())
