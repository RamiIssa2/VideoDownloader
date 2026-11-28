"""The application's main window: a sidebar and one widget per page."""

from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.core.session import DownloadSession
from app.infra.settings import Settings
from app.ui.download_page import DownloadPage
from app.ui.settings_page import SettingsPage


class MainWindow(QMainWindow):
    def __init__(self, session: DownloadSession, settings: Settings) -> None:
        super().__init__()
        self.setWindowTitle(self.tr("Video Downloader"))
        self.setMinimumSize(800, 560)
        self.resize(1000, 650)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(180)
        # New pages go above the stretch (top) or below it (bottom).
        self._top = QVBoxLayout()
        self._bottom = QVBoxLayout()
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.addLayout(self._top)
        sidebar_layout.addStretch(1)
        sidebar_layout.addLayout(self._bottom)

        self._pages = QStackedWidget()
        self._buttons = QButtonGroup(self)

        self._download_page = DownloadPage(session, settings)
        self._add_page(self.tr("Download"), self._download_page, self._top)
        self._add_page(self.tr("Settings"), SettingsPage(), self._bottom)
        self._buttons.buttons()[0].setChecked(True)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(sidebar)
        layout.addWidget(self._pages, 1)
        self.setCentralWidget(central)

    def _add_page(self, title: str, page: QWidget, area: QVBoxLayout) -> None:
        self._pages.addWidget(page)
        button = QPushButton(title)
        button.setCheckable(True)
        self._buttons.addButton(button)  # only one stays checked
        button.clicked.connect(lambda: self._pages.setCurrentWidget(page))
        area.addWidget(button)

    def closeEvent(self, event) -> None:
        if self._download_page.is_downloading():
            answer = QMessageBox.question(
                self, self.tr("Download in progress"),
                self.tr("Stop the download and close? Partial files will be kept."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._download_page.shutdown()
        event.accept()
