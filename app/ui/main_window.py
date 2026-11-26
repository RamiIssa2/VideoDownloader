"""The application's main window."""

from PySide6.QtWidgets import QMainWindow


class MainWindow(QMainWindow):
    """Empty for now. The sidebar and pages are added in Milestone 2."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(self.tr("Video Downloader"))
        self.setMinimumSize(800, 500)
        self.resize(1000, 650)
