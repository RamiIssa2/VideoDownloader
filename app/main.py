"""Application entry point. Run from the project root: python -m app.main"""

import logging
import sys

from PySide6.QtWidgets import QApplication

from app.engine.ytdlp import YtDlpEngine
from app.infra.logging_setup import setup_logging
from app.infra.pending import PendingStore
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
    apply_theme(app)

    settings_file = default_settings_file()
    window = MainWindow(YtDlpEngine(TOOLS_DIR), Settings(settings_file),
                        PendingStore(settings_file.with_name("pending.json")))
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
