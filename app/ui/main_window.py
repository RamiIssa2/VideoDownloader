"""The application's main window: a sidebar and one widget per page."""

import logging
from pathlib import Path

from PySide6.QtCore import QEvent, QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from app.core.manager import DownloadManager
from app.core.queue_watch import QueueResult, QueueWatcher
from app.core.table_view import Action
from app.engine.ytdlp import YtDlpEngine
from app.infra.power import shut_down_pc
from app.infra.settings import Settings
from app.ui.download_area import DownloadArea
from app.infra import appupdate, toolsetup
from app.ui.app_icon import app_icon
from app.ui.tools_page import ToolsSetupPage
from app.ui.downloads_controller import DownloadsController
from app.ui.downloads_page import DownloadsPage
from app.infra.paths import LOGS_DIR
from app.ui.log_page import LogPage
from app.infra.paths import TOOLS_DIR
from app.ui.about_page import AboutPage
from app.ui.guide.overlay import GuideOverlay
from app.ui.icons import icon
from app.ui.shutdown_dialog import ShutdownDialog
from app.ui.help_page import HelpPage
from app.ui.settings_page import SettingsPage
from app.ui.widgets.floating import FloatingPanel

log = logging.getLogger(__name__)


def _short(title: str, limit: int = 100) -> str:
    return title if len(title) <= limit else title[:limit - 1] + "…"


class MainWindow(QMainWindow):
    def __init__(
        self, engine: YtDlpEngine, settings: Settings, manager: DownloadManager
    ) -> None:
        super().__init__()
        self._services_started = False
        self.setWindowIcon(app_icon())      # the taskbar button uses this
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
        settings_page = SettingsPage(settings, self.controller)
        settings_page.restart_requested.connect(self.request_restart)
        self._add_page(self.tr("Settings"), settings_page, self._bottom)
        self.help = HelpPage()
        self._add_page(self.tr("Help"), self.help, self._bottom)
        self.about = AboutPage(settings, TOOLS_DIR, self.controller)
        self._add_page(self.tr("About"), self.about, self._bottom)
        self._about_button = self._buttons.buttons()[-1]
        self._settings = settings
        self.help.guide_requested.connect(self.show_guide)
        self._dot = QLabel(self._about_button)
        self._dot.setObjectName("updateDot")
        self._dot.setFixedSize(6, 6)
        self._dot.hide()
        self.about.badge.connect(self._set_badge)
        self._buttons.buttons()[0].setChecked(True)

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(sidebar)
        layout.addWidget(self._pages, 1)
        # The tools page replaces everything until the tools are in place.
        self._root = QStackedWidget()
        self._root.addWidget(central)
        self._tools_page = ToolsSetupPage(settings, TOOLS_DIR)
        self._tools_page.ready.connect(self._tools_ready)
        self._tools_page.back.connect(self._tools_back)
        self._root.addWidget(self._tools_page)
        self.setCentralWidget(self._root)
        self.floating = FloatingPanel(central)
        self.floating.toast.changed.connect(self._place_floating)
        self.about.notice.connect(self.floating.toast.show_text)
        self._tray = None
        self.restart_pending = False       # set while the app closes to start again
        self._watcher = QueueWatcher()
        self.controller.changed.connect(self._check_queue)
        self.about.repair_requested.connect(self._show_tools_page)
        self.about.update_tools_requested.connect(self._show_tools_update)
        self.about.install_requested.connect(self._install_update)
        problems = toolsetup.problems(toolsetup.check_tools(TOOLS_DIR))
        if problems:
            self._show_tools_page(toolsetup.check_tools(TOOLS_DIR))
        else:
            self._start_services()

    def _start_services(self) -> None:
        """What happens after the start, once the tools are in place."""
        if self._services_started:
            return
        self._services_started = True
        # The automatic check (if switched on and due) runs shortly after start.
        QTimer.singleShot(3000, self.about.auto_check_if_due)
        if not self._settings.guide_seen:
            QTimer.singleShot(600, self.show_guide)

    def _install_update(self, setup: str) -> None:
        """Start the checked installer, then close so it can replace the app."""
        try:
            appupdate.start_installer(Path(setup))
        except OSError:
            log.warning("The installer could not be started", exc_info=True)
            self.about.notice.emit(self.tr("The installer could not be started."))
            return
        log.info("Installing the update; closing the app")
        self.close()

    def _show_tools_page(self, status) -> None:
        self._tools_page.show_problems(status)
        self._root.setCurrentWidget(self._tools_page)

    def _show_tools_update(self, components) -> None:
        self._tools_page.show_update(components)
        self._root.setCurrentWidget(self._tools_page)

    def _tools_back(self) -> None:
        self._root.setCurrentIndex(0)

    def _tools_ready(self) -> None:
        message, self._tools_page.last_message = self._tools_page.last_message, ""
        self._root.setCurrentIndex(0)
        self.about.tools_updated()
        if message:
            self.about.notice.emit(message)
        self._start_services()

    def show_guide(self) -> None:
        if getattr(self, "_guide", None) is not None:
            return
        keys = ("downloads", "logs", "settings", "help", "about")
        nav = {f"nav_{key}": button
               for key, button in zip(keys, self._buttons.buttons())}
        guide = GuideOverlay(self, self._pages, nav=nav)
        guide.closed.connect(self._guide_closed)
        self._guide = guide
        guide.start()

    def _guide_closed(self) -> None:
        self._guide = None
        self._settings.guide_seen = True

    def _set_badge(self, on: bool) -> None:
        self._badge_on = on
        self._place_dot()

    def _place_dot(self) -> None:
        button = self._about_button
        self._dot.move(max(0, button.width() - 20), (button.height() - 6) // 2)
        self._dot.setVisible(getattr(self, "_badge_on", False))
        self._dot.raise_()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._place_dot)

    def _place_floating(self) -> None:
        self.floating.place(self.centralWidget().width(), 12)
        # Top centre of the window.
        self.floating.move(max(0, (self.centralWidget().width()
                                   - self.floating.width()) // 2), 12)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "floating"):
            self._place_floating()
            self._place_dot()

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

    def _check_queue(self) -> None:
        """When the queue has finished: the notification, then what the person
        chose for "When all downloads finish"."""
        result = self._watcher.update(self.controller.manager)
        if result is None:
            return
        if self._settings.notify and not self.isActiveWindow():
            self._notify(result)
        action = self._settings.after_queue
        if action == "close":
            QTimer.singleShot(0, self.close)
        elif action == "shutdown":
            QTimer.singleShot(0, self._ask_shutdown)

    def _notify(self, result: QueueResult) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        see = self.tr("Open the app to see why.")
        if result.finished + result.failed == 1:
            name = _short((result.finished_titles + result.failed_titles)[0])
            if result.failed:
                title, text = self.tr("Download failed"), f"{name}. {see}"
            else:
                title, text = self.tr("Download finished"), name
        else:
            if result.finished and result.failed:
                text = self.tr("{} finished, {} failed.").format(
                    result.finished, result.failed)
            elif result.failed:
                text = self.tr("{} failed.").format(result.failed)
            else:
                text = self.tr("{} finished.").format(result.finished)
            if result.failed:
                text += " " + see
            title = (self.tr("Downloads finished") if result.finished
                     else self.tr("Downloads failed"))
        tray = self._ensure_tray()
        tray.show()                        # the message needs the icon
        tray.showMessage(
            title, text, QSystemTrayIcon.MessageIcon.Information, 8000)
        QTimer.singleShot(15000, self._hide_tray_if_shown)

    # ----- the tray icon (minimized, or started by Windows) -----

    def _ensure_tray(self) -> QSystemTrayIcon:
        if self._tray is None:
            self._tray = QSystemTrayIcon(app_icon(), self)
            self._tray.setToolTip(self.tr("Video Downloader"))
            menu = QMenu(self)
            menu.addAction(self.tr("Open"), self.restore_from_tray)
            menu.addAction(self.tr("Quit"), self._quit_from_tray)
            self._tray_menu = menu
            self._tray.setContextMenu(menu)
            self._tray.activated.connect(self._on_tray_activated)
        return self._tray

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore_from_tray()

    def _hide_tray_if_shown(self) -> None:
        """The icon is only there while the window is hidden (or for a message)."""
        if self._tray is not None and self.isVisible():
            self._tray.hide()

    def minimize_to_tray(self) -> bool:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return False
        tray = self._ensure_tray()
        tray.show()
        self.hide()
        if not self._settings.tray_hint_seen:      # once: where did it go?
            self._settings.tray_hint_seen = True
            tray.showMessage(
                self.tr("Video Downloader is still running"),
                self.tr("It is in the tray now. Click its icon to open it "
                        "again, or right-click it and choose Quit."),
                QSystemTrayIcon.MessageIcon.Information, 8000)
        return True

    def restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self._tray is not None:
            self._tray.hide()

    def _quit_from_tray(self) -> None:
        self.restore_from_tray()       # so a question about downloads can be seen
        self.close()

    def start_in_tray(self) -> bool:
        """Windows started the app: open in the tray, no window. Not done when
        the person has something to do first (the guide, or the tools screen).
        False: show the window as usual."""
        if (not self._settings.guide_seen or self._root.currentIndex() != 0
                or not QSystemTrayIcon.isSystemTrayAvailable()):
            return False
        self._ensure_tray().show()
        log.info("Started by Windows: waiting in the tray")
        return True

    def _ask_shutdown(self) -> None:
        if ShutdownDialog(self).exec() == QDialog.DialogCode.Accepted:
            if self.close():
                shut_down_pc()
        else:
            self._settings.after_queue = "nothing"

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        # Minimizing sends the window to the tray, not the taskbar.
        if (event.type() == QEvent.Type.WindowStateChange and self.isMinimized()
                and QSystemTrayIcon.isSystemTrayAvailable()):
            QTimer.singleShot(0, self.minimize_to_tray)
        # Back from another program: files may have been moved or deleted.
        if (event.type() == QEvent.Type.ActivationChange and self.isActiveWindow()
                and hasattr(self, "downloads")):
            self.downloads.check_files()

    def request_restart(self) -> None:
        """Close the app; main() then starts it again (a language change)."""
        self.restart_pending = True
        self.restore_from_tray()
        self.close()                  # asks first if a download is running
        if self.isVisible():          # the person said no: no restart
            self.restart_pending = False

    def closeEvent(self, event) -> None:
        if self.controller.is_downloading():
            answer = QMessageBox.question(
                self, self.tr("Download in progress"),
                self.tr("Stop the download and close? It will be shown as paused "
                        "next time."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                self.restart_pending = False
                event.ignore()
                return
        self.new_download.shutdown()
        self.controller.shutdown()
        if self._tray is not None:
            self._tray.hide()          # no ghost icon after quitting
        event.accept()
