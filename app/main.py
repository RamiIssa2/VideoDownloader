"""Application entry point. Run from the project root: python -m app.main"""

import sys

from PySide6.QtWidgets import QApplication

from app.ui.main_window import MainWindow


def main() -> int:
    """Create the Qt application, show the main window and run until closed."""
    app = QApplication(sys.argv)
    app.setApplicationName("Video Downloader")

    window = MainWindow()
    window.show()

    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
