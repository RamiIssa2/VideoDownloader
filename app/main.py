"""Application entry point. Run from the project root: python -m app.main"""

import logging
import sys

from PySide6.QtWidgets import QApplication

from app.core.manager import DownloadManager
from app.engine.ytdlp import YtDlpEngine
from app.infra.history import HistoryStore
from app.infra.logging_setup import set_detailed_logging, setup_logging
from app.infra.pending import PendingStore
from app.infra.seen_playlists import SeenPlaylists
from app.infra.paths import LOGS_DIR, TOOLS_DIR
from app.infra.settings import Settings, default_settings_file
from app.ui.main_window import MainWindow
from app.ui.theme import apply_theme


def _log_unexpected_error(kind, value, traceback) -> None:
    logging.getLogger("app").critical(
        "Unhandled error", exc_info=(kind, value, traceback))
    sys.__excepthook__(kind, value, traceback)


def main() -> int:
    """Create the Qt application, show the main window and run until closed."""
    setup_logging(LOGS_DIR)
    sys.excepthook = _log_unexpected_error

    app = QApplication(sys.argv)
    app.setApplicationName("Video Downloader")
    settings_file = default_settings_file()
    settings = Settings(settings_file)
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
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
