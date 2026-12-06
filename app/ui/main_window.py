"""The application's main window: a sidebar and one widget per page."""

from PySide6.QtCore import QEvent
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

from app.core.manager import DownloadManager
from app.core.table_view import Action
from app.engine.ytdlp import YtDlpEngine
from app.infra.settings import Settings
from app.ui.download_area import DownloadArea
from app.ui.downloads_controller import DownloadsController
from app.ui.downloads_page import DownloadsPage
from app.infra.paths import LOGS_DIR
from app.ui.log_page import LogPage
from app.ui.settings_page import SettingsPage


class MainWindow(QMainWindow):
    def __init__(
        self, engine: YtDlpEngine, settings: Settings, manager: DownloadManager
    ) -> None:
        super().__init__()
        self.setWindowTitle(self.tr("Video Downloader"))
        self.setMinimumSize(940, 560)
        self.resize(1140, 660)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(150)
        # New pages go above the stretch (top) or below it (bottom).
        self._top = QVBoxLayout()
        self._bottom = QVBoxLayout()
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.addLayout(self._top)
        sidebar_layout.addStretch(1)
        sidebar_layout.addLayout(self._bottom)

        self._pages = QStackedWidget()
        self._buttons = QButtonGroup(self)

        self.controller = DownloadsController(manager)
        self.downloads = DownloadsPage(self.controller)
        self.new_download = DownloadArea(engine, settings)
        # "Downloads" holds the list and the New download screen.
        self.section = QStackedWidget()
        self.section.addWidget(self.downloads)
        self.section.addWidget(self.new_download)
        self.downloads.new_requested.connect(self.show_new_download)
        self.new_download.back_requested.connect(self.show_downloads)
        self.new_download.download_requested.connect(self._start)
        self.new_download.playlist_requested.connect(self._start_playlist)
        for page in self.new_download.pages.values():
            page.name_in_list = self.controller.manager.name_taken
            page.video_status = self.controller.manager.video_status
            page.playlist_seen = self.controller.manager.note_playlist

        self._add_page(self.tr("Downloads"), self.section, self._top,
                       self.show_downloads)
        self._add_page(self.tr("Logs"), LogPage(LOGS_DIR), self._bottom)
        self.settings_page = SettingsPage(settings, self.controller)
        self.settings_page.settings_reset.connect(self._settings_reset)
        self._add_page(self.tr("Settings"), self.settings_page, self._bottom)
        self._buttons.buttons()[0].setChecked(True)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(sidebar)
        layout.addWidget(self._pages, 1)
        self.setCentralWidget(central)

    def _settings_reset(self) -> None:
        for page in self.new_download.pages.values():
            page.settings_reset()

    def show_downloads(self) -> None:
        self.section.setCurrentWidget(self.downloads)
        self.downloads.check_files()

    def show_new_download(self) -> None:
        self.new_download.open()
        self.section.setCurrentWidget(self.new_download)

    def _start(self, page, start) -> None:
        """Settle duplicates and name clashes first; only then join the queue."""
        manager = self.controller.manager
        existing = manager.find_duplicate(
            start.session.link, start.mode, start.max_quality, start.folder)
        if existing is not None:
            self._duplicate(page, existing, start)
            return
        if start.name and manager.name_taken(start.folder, start.name):
            page.name_taken(manager.free_name(start.folder, start.name))
            return
        self.controller.add(
            start.session, start.folder, start.name, start.mode,
            start.max_quality, start.overwrite)
        page.accepted()
        self.show_downloads()

    def _start_playlist(self, page, items) -> None:
        self.controller.add_playlist(items)
        page.accepted()
        self.show_downloads()

    def _duplicate(self, page, existing, start) -> None:
        self.show_downloads()  # the popup belongs to the list
        choice = self.downloads.ask_duplicate(existing, start.session.connection)
        if choice is None:  # Close: back to the new download, as it was
            self.show_new_download()
            return
        page.accepted()  # the new one isn't added; start the page afresh
        self.downloads.select_record(existing.id)
        if choice == "resume":
            self.controller.resume(existing.id)
        elif choice == "error":
            self.downloads.perform(existing.id, Action.RETRY)

    def _add_page(self, title: str, page: QWidget, area: QVBoxLayout,
                  on_click=None) -> None:
        self._pages.addWidget(page)
        button = QPushButton(title)
        button.setCheckable(True)
        self._buttons.addButton(button)  # only one stays checked
        def show(_checked=False) -> None:
            self._pages.setCurrentWidget(page)
            if on_click is not None:
                on_click()

        button.clicked.connect(show)
        area.addWidget(button)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        # Back from another program: files may have been moved or deleted.
        if (event.type() == QEvent.Type.ActivationChange and self.isActiveWindow()
                and hasattr(self, "downloads")):
            self.downloads.check_files()

    def closeEvent(self, event) -> None:
        if self.controller.is_downloading():
            answer = QMessageBox.question(
                self, self.tr("Download in progress"),
                self.tr("Stop the download and close? It will be shown as paused "
                        "next time."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self.new_download.shutdown()
        self.controller.shutdown()
        event.accept()
