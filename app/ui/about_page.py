"""The About page: versions, and updating yt-dlp (only when asked, or by the
automatic check if it is switched on)."""

import logging
import os
import time
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar,
    QPushButton, QScrollArea, QVBoxLayout, QWidget)

from app.core.models import ConnectionMode
from app.infra import appupdate, toolsetup, toolupdate, updates
from app.infra.tool_sources import MINIMUM_VERSIONS
from app.infra.paths import FROZEN
from app.infra.settings import Settings
from app.ui.app_update_worker import AppUpdateWorker
from app.ui.update_worker import UpdateWorker
from app.ui.theme import COLORS, notifier
from app.ui.widgets.choice import DropUpChoice
from app.ui.widgets.popup_note import PopupNote
from app.ui.widgets.common import plain_label
from app.ui.widgets.page_header import PageHeader, add_section
from app.ui.widgets.short_warning import ShortWarning
from app.version import APP_NAME, APP_VERSION

log = logging.getLogger(__name__)


class AboutPage(QWidget):
    notice = Signal(str)       # a short message for the floating toast
    badge = Signal(bool)       # show or hide the blue dot on the sidebar button
    repair_requested = Signal(object)   # {tool: status}: open the tools screen
    install_requested = Signal(str)     # the checked installer: run it and close
    update_tools_requested = Signal(object)   # [tool, ...]: open the update screen

    def __init__(self, settings: Settings, tools_dir, controller) -> None:
        super().__init__()
        self._settings = settings
        self._tools = tools_dir
        self._controller = controller
        self._current = ""
        self._versions: dict = {}      # what runs now: {tool: x.y.z}
        self._tools_latest: dict = {}  # newest versions found by Check the tools
        self._tools_newer: list[str] = []
        self._announced_old = False
        self._silent = False           # the running check is the automatic one
        self.worker = UpdateWorker(tools_dir)
        self.worker.versions.connect(self._on_versions)
        self.worker.checked.connect(self._on_checked)
        self.worker.check_failed.connect(self._on_check_failed)
        self.worker.finished.connect(self._on_finished)
        self.worker.tools_checked.connect(self._on_tools_checked)
        self.worker.tools_report.connect(self._on_tools_report)
        self._release = None           # the newest release found by a check
        self._setup_path = ""          # a downloaded and checked installer
        self._app_silent = False
        self._install_after_check = False
        self.app_worker = AppUpdateWorker()
        self.app_worker.checked.connect(self._on_app_checked)
        self.app_worker.check_failed.connect(self._on_app_check_failed)
        self.app_worker.progress.connect(self._on_app_progress)
        self.app_worker.downloaded.connect(self._on_app_downloaded)
        self.app_worker.failed.connect(self._on_app_failed)
        self.app_worker.stopped.connect(self._on_app_stopped)
        try:
            appupdate.cleanup_old(self.app_worker.folder(), APP_VERSION)
        except OSError:
            pass

        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        self.folder_button = QPushButton(self.tr("Open tools folder"))
        self.folder_button.clicked.connect(lambda _c=False: self._open_tools())
        page.addWidget(PageHeader(self.tr("About"), self.folder_button))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        page.addWidget(scroll, 1)
        page.addWidget(self._build_connection_bar())
        content = QWidget()
        scroll.setWidget(content)
        root = QVBoxLayout(content)
        root.setContentsMargins(28, 6, 28, 24)
        root.setSpacing(12)
        _title, layout = add_section(root, APP_NAME, first=True)
        layout.addWidget(QLabel(self.tr("Version {}").format(APP_VERSION)))
        app_row = QHBoxLayout()
        app_row.setSpacing(10)
        self.app_check_button = QPushButton(self.tr("Check for app updates"))
        self.app_check_button.clicked.connect(lambda _c=False: self.check_app(False))
        app_row.addWidget(self.app_check_button)
        self.app_install_button = QPushButton("")
        self.app_install_button.setObjectName("primary")
        self.app_install_button.clicked.connect(lambda _c=False: self._app_install())
        app_row.addWidget(self.app_install_button)
        self.app_stop_button = QPushButton(self.tr("Stop"))
        self.app_stop_button.clicked.connect(lambda _c=False: self.app_worker.cancel())
        self.app_stop_button.hide()
        app_row.addWidget(self.app_stop_button)
        app_row.addStretch(1)
        layout.addLayout(app_row)
        self.app_status = plain_label("muted")
        layout.addWidget(self.app_status)
        # What is new in the available version: plain text, a fixed height,
        # scrolls inside, so a long description never grows the page.
        self.app_notes = QPlainTextEdit()
        self.app_notes.setReadOnly(True)
        self.app_notes.setMaximumHeight(110)
        self.app_notes.hide()
        layout.addWidget(self.app_notes)
        self.app_bar = QProgressBar()
        self.app_bar.setRange(0, 1000)
        self.app_bar.setTextVisible(False)
        self.app_bar.setFixedHeight(6)
        self.app_bar.hide()
        layout.addWidget(self.app_bar)
        _title, layout = add_section(root, self.tr("yt-dlp"), first=False)
        self.version_label = QLabel("")
        layout.addWidget(self.version_label)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.check_button = QPushButton(self.tr("Check for updates"))
        self.check_button.clicked.connect(lambda _c=False: self.check(False))
        row.addWidget(self.check_button)
        self.update_button = QPushButton("")
        self.update_button.clicked.connect(lambda _c=False: self._update())
        row.addWidget(self.update_button)
        self.restore_button = QPushButton("")
        self.restore_button.clicked.connect(lambda _c=False: self._restore())
        row.addWidget(self.restore_button)
        row.addStretch(1)
        layout.addLayout(row)
        self.status = plain_label("muted")
        layout.addWidget(self.status)
        # yt-dlp's updater reports no percentage, so this only shows "working".
        self.busy_bar = QProgressBar()
        self.busy_bar.setRange(0, 0)
        self.busy_bar.setTextVisible(False)
        self.busy_bar.setFixedHeight(6)
        self.busy_bar.hide()
        layout.addWidget(self.busy_bar)

        self.tools_info = ShortWarning(
            self.tr("Other tools: ffmpeg and deno"), "",
            object_name="muted")
        layout.addWidget(self.tools_info)
        tools_row = QHBoxLayout()
        tools_row.setSpacing(10)
        self.verify_button = QPushButton(self.tr("Check the tools"))
        self.verify_button.clicked.connect(lambda _c=False: self._verify_tools())
        tools_row.addWidget(self.verify_button)
        self.update_tools_button = QPushButton(self.tr("Update tools"))
        self.update_tools_button.clicked.connect(lambda _c=False: self._update_tools())
        tools_row.addWidget(self.update_tools_button)
        self.restore_tools_button = QPushButton(self.tr("Restore tools"))
        self.restore_tools_button.clicked.connect(lambda _c=False: self._restore_tools())
        tools_row.addWidget(self.restore_tools_button)
        tools_row.addStretch(1)
        layout.addLayout(tools_row)
        root.addStretch(1)
        self._load()
        self.worker.read_versions()      # also sets the dot at the start

    def _build_connection_bar(self) -> QWidget:
        """Fixed at the bottom of the page: the warning on the left (its details
        float above it), the connection choice on the right (its list opens
        upward). Nothing here pushes the page."""
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(28, 6, 28, 12)
        row.setSpacing(10)
        self.direct_warning = QLabel()
        self.direct_warning.setObjectName("warning")
        self.direct_warning.setTextFormat(Qt.TextFormat.RichText)
        self.direct_warning.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.direct_warning.linkActivated.connect(lambda _l: self._show_direct_details())
        self.direct_note = PopupNote(self, self.tr(
            "Direct skips your system proxy or VPN settings, so GitHub sees "
            "your own IP address. Updates only contact GitHub, never YouTube."))
        row.addWidget(self.direct_warning)
        row.addStretch(1)          # keeps the connection choice at the right
        row.addWidget(QLabel(self.tr("Connection for updates")))
        self.connection = DropUpChoice()
        self.connection.addItem(self.tr("System proxy"), False)
        self.connection.addItem(self.tr("Direct"), True)
        self.connection.currentIndexChanged.connect(self._on_connection)
        row.addWidget(self.connection)
        self._direct_note_closed = 0.0
        self.direct_note.closed.connect(self._note_closed)
        self._render_direct_warning()
        notifier.changed.connect(self._render_direct_warning)   # the link's colour
        return bar

    def _note_closed(self) -> None:
        self._direct_note_closed = time.monotonic()

    def _render_direct_warning(self) -> None:
        name = self.tr("See more")
        self.direct_warning.setText(
            self.tr("Direct may expose your own IP address.")
            + f' <a href="more" style="color:{COLORS["accent_hover"]}; '
              f'text-decoration:none; font-weight:600">{name}</a>')

    def _show_direct_details(self) -> None:
        # A click on the link while the card is open first closes it (like a
        # click anywhere else); that same click must not open it again.
        if time.monotonic() - self._direct_note_closed < 0.4:
            return
        self.direct_note.show_above(self.direct_warning)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._load()               # after a reset in Settings, for example

    # ----- state -----

    def _load(self) -> None:
        s = self._settings
        self.connection.blockSignals(True)
        self.connection.setCurrentIndex(1 if s.update_direct else 0)
        self.connection.blockSignals(False)
        self.direct_warning.setVisible(s.update_direct)
        self._refresh_buttons()

    def _pending(self) -> str:
        """The newest version found by a check, if it is newer than the one in
        use. It is kept after a restore, so the update is offered again."""
        known = self._settings.known_update
        if known and self._current and updates.is_newer(known, self._current):
            return known
        return ""

    def _refresh_buttons(self) -> None:
        known = self._pending()
        newer = bool(known)
        self.badge.emit(newer or bool(self._pending_app())
                        or bool(self._tools_too_old()))
        self._refresh_app()
        self.update_button.setVisible(newer)
        self.update_button.setText(self.tr("Update yt-dlp to {}").format(known))
        self.update_button.setEnabled(not self._controller.is_downloading())
        self.update_button.setToolTip(
            self.tr("Wait until the downloads finish.")
            if self._controller.is_downloading() else "")
        backup = updates.restorable(self._tools, self._current)
        self.restore_button.setVisible(backup is not None)
        self.restore_button.setText(self.tr("Restore version {}").format(backup))
        self.restore_button.setEnabled(not self._controller.is_downloading())
        self._refresh_tools_buttons()

    # ----- ffmpeg and deno (Update tools / Restore tools) -----

    def _tools_too_old(self) -> list[str]:
        return toolupdate.too_old(self._versions)

    def _tools_todo(self) -> list[str]:
        return list(dict.fromkeys(self._tools_too_old() + self._tools_newer))

    def _refresh_tools_buttons(self) -> None:
        busy = self._controller.is_downloading()
        todo = self._tools_todo()
        self.update_tools_button.setVisible(bool(todo))
        self.update_tools_button.setEnabled(not busy and not self.worker.busy)
        self.update_tools_button.setToolTip(
            self.tr("Wait until the downloads finish.") if busy
            else self.tr("Updates: {}").format(", ".join(todo)))
        saved = toolsetup.backups(self._tools)
        self.restore_tools_button.setVisible(bool(saved))
        self.restore_tools_button.setEnabled(not busy and not self.worker.busy)
        self.restore_tools_button.setToolTip(
            self.tr("Back to: {}").format(
                ", ".join(f"{n} {v}".strip() for n, v in saved.items()))
            if saved else "")

    def _update_tools(self) -> None:
        todo = self._tools_todo()
        if not todo or self._controller.is_downloading() or self.worker.busy:
            return
        self.update_tools_requested.emit(todo)

    def tools_updated(self) -> None:
        """Back from the update screen: look at the tools again."""
        self._tools_newer = []
        self._tools_latest = {}
        self.worker.read_versions()
        self._refresh_buttons()

    def _restore_tools(self) -> None:
        if self._controller.is_downloading() or self.worker.busy:
            return
        self.busy_bar.show()
        self.status.setText(self.tr("Restoring the tools…"))
        self.restore_tools_button.setEnabled(False)
        self.worker.restore_tools()

    # ----- the app's own update -----

    def _pending_app(self) -> str:
        known = self._settings.known_app_update
        return known if known and updates.is_newer(known, APP_VERSION) else ""

    def _refresh_app(self) -> None:
        known = self._pending_app()
        shown = (self._release is not None and self._release.version == known
                 and bool(self._release.notes))
        if shown:
            self.app_notes.setPlainText(self._release.notes)
        self.app_notes.setVisible(bool(known) and shown)
        downloading = self.app_worker.busy and self.app_stop_button.isVisible()
        self.app_install_button.setVisible(bool(known) and not downloading)
        if self._setup_path:
            self.app_install_button.setText(self.tr("Install and restart"))
        else:
            self.app_install_button.setText(
                self.tr("Download and install {}").format(known))
        busy = self._controller.is_downloading()
        can = FROZEN and not self.app_worker.busy
        self.app_install_button.setEnabled(can and not (busy and bool(self._setup_path)))
        if not FROZEN:
            self.app_install_button.setToolTip(
                self.tr("Updates are installed only in the installed app."))
        elif busy and self._setup_path:
            self.app_install_button.setToolTip(self.tr("Wait until the downloads finish."))
        else:
            self.app_install_button.setToolTip("")

    def check_app(self, silent: bool) -> None:
        if self.app_worker.busy:
            return
        self._app_silent = silent
        if not silent:
            self.app_status.setText(self.tr("Checking…"))
            self.app_check_button.setEnabled(False)
            self.app_bar.setRange(0, 0)          # moving bar: working
            self.app_bar.show()
        log.info("Checking for a newer app version (%s)",
                 "automatic" if silent else "asked")
        self.app_worker.check(self._connection())

    def _end_app_check(self) -> None:
        self.app_check_button.setEnabled(True)
        self.app_bar.hide()
        self.app_bar.setRange(0, 1000)

    def _on_app_checked(self, release) -> None:
        self._end_app_check()
        self._release = release
        log.info("Update check: newest app version is %s", release.version)
        if updates.is_newer(release.version, APP_VERSION):
            self._settings.known_app_update = release.version
            if self._app_silent:
                self.notice.emit(self.tr("A new version of Video Downloader ({}) is "
                                         "available. See it in the About page.")
                                 .format(release.version))
            else:
                self.app_status.setText(
                    self.tr("Version {} is available.").format(release.version))
            if self._install_after_check:
                self._install_after_check = False
                self._app_install()
        else:
            self._settings.known_app_update = ""
            self._install_after_check = False
            if not self._app_silent:
                self.app_status.setText(self.tr("Video Downloader is up to date."))
        self.badge.emit(bool(self._pending()) or bool(self._pending_app())
                        or bool(self._tools_too_old()))
        self._refresh_app()

    def _on_app_check_failed(self, message: str) -> None:
        self._end_app_check()
        self._install_after_check = False
        if not self._app_silent:
            self.app_status.setText(message)

    def _app_install(self) -> None:
        """The button: download the installer, then (a second click) run it."""
        if self._setup_path:
            if self._controller.is_downloading():
                self.app_status.setText(self.tr("Wait until the downloads finish."))
                return
            self.app_status.setText(self.tr("Installing… the app closes and starts again."))
            self.install_requested.emit(self._setup_path)
            return
        if self.app_worker.busy:
            return
        if self._release is None or not updates.is_newer(self._release.version, APP_VERSION):
            self._install_after_check = True        # look again first
            self.check_app(False)
            return
        self.app_bar.setValue(0)
        self.app_bar.show()
        self.app_stop_button.show()
        self.app_check_button.setEnabled(False)
        self.app_status.setText(self.tr("Downloading…"))
        self.app_worker.download(self._release, self._connection())
        self._refresh_app()

    def _on_app_progress(self, done, total) -> None:
        if total and total > 0:
            self.app_bar.setValue(int(done * 1000 / total))
            self.app_status.setText(self.tr("Downloading: {} of {} MB").format(
                done // 2**20, total // 2**20))
        else:
            self.app_status.setText(self.tr("Downloading: {} MB").format(done // 2**20))

    def _after_app_download(self) -> None:
        self.app_bar.hide()
        self.app_stop_button.hide()
        self.app_check_button.setEnabled(True)

    def _on_app_downloaded(self, path: str) -> None:
        self._setup_path = path
        self._after_app_download()
        self.app_status.setText(self.tr("Downloaded and checked. Click Install and "
                                        "restart when you are ready."))
        self._refresh_app()

    def _on_app_failed(self, message: str) -> None:
        self._after_app_download()
        self.app_status.setText(message)
        self._refresh_app()

    def _on_app_stopped(self) -> None:
        self._after_app_download()
        self.app_status.setText(self.tr("Stopped. Click Download and install to continue."))
        self._refresh_app()

    def _connection(self) -> ConnectionMode:
        return (ConnectionMode.DIRECT if self._settings.update_direct
                else ConnectionMode.SYSTEM_PROXY)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.worker.read_versions()
        self._refresh_buttons()

    def _on_versions(self, found: dict) -> None:
        self._current = found.get("yt-dlp") or ""
        self.version_label.setText(
            self.tr("Version {}").format(self._current) if self._current
            else self.tr("yt-dlp doesn't run. Check the tools folder."))
        self._versions = found
        self._show_tools_info()
        old = self._tools_too_old()
        if old and not self._announced_old:
            self._announced_old = True
            self.notice.emit(self.tr(
                "{} is too old for this app. Update it in the About page.").format(
                    ", ".join(old)))
        self._refresh_buttons()

    def _show_tools_info(self) -> None:
        old = self._tools_too_old()
        lines = []
        for name, version in self._versions.items():
            if name == "yt-dlp":
                continue
            line = f"{name} {version or self.tr('not found')}"
            if name in old:
                line += " - " + self.tr("too old for this app (needs {} or newer)").format(
                    MINIMUM_VERSIONS[name])
            elif name in self._tools_newer:
                line += " - " + self.tr("{} is available").format(self._tools_latest[name])
            lines.append(line)
        self.tools_info.set_text(self.tr("Other tools: ffmpeg and deno"), "\n".join(lines),
                                 keep_expanded=True)

    # ----- checking -----

    def check(self, silent: bool) -> None:
        if self.worker.busy:
            return
        self._silent = silent
        if not silent:
            self.busy_bar.show()
            self.status.setText(self.tr("Checking…"))
            self.check_button.setEnabled(False)
        log.info("Checking for a newer yt-dlp (%s)",
                 "automatic" if silent else "asked")
        self.worker.check(self._connection())

    def auto_check_if_due(self) -> None:
        s = self._settings
        if s.auto_update_check and updates.is_due(
                s.last_update_check, s.update_gap, datetime.now()):
            self.check(True)
            self.check_app(True)

    def _on_checked(self, tag: str) -> None:
        s = self._settings
        s.last_update_check = time.time()
        self.check_button.setEnabled(True)
        self.busy_bar.hide()
        log.info("Update check: newest yt-dlp is %s", tag)
        s.known_update = tag
        if self._current and not updates.is_newer(tag, self._current):
            if not self._silent:
                self.status.setText(self.tr("yt-dlp is up to date."))
        else:
            if self._silent:
                self.notice.emit(self.tr("A new yt-dlp version ({}) is available. "
                                         "See it in the About page.").format(tag))
            else:
                self.status.setText(self.tr("Version {} is available.").format(tag))
        self._refresh_buttons()

    def _on_check_failed(self, message: str) -> None:
        self._settings.last_update_check = time.time()   # no retry
        self.check_button.setEnabled(True)
        self.busy_bar.hide()
        if not self._silent:
            self.status.setText(message)

    # ----- updating -----

    def _update(self) -> None:
        tag = self._pending()
        if not tag or self._controller.is_downloading() or self.worker.busy:
            return
        self.busy_bar.show()
        self.status.setText(self.tr("Updating… this can take a minute."))
        for b in (self.update_button, self.restore_button, self.check_button):
            b.setEnabled(False)
        self.worker.update(tag, self._connection())

    def _restore(self) -> None:
        if self._controller.is_downloading() or self.worker.busy:
            return
        self.busy_bar.show()
        self.status.setText(self.tr("Restoring…"))
        for b in (self.update_button, self.restore_button, self.check_button):
            b.setEnabled(False)
        self.worker.restore()

    def _on_finished(self, ok: bool, message: str) -> None:
        self.status.setText(message)
        self.busy_bar.hide()
        self.check_button.setEnabled(True)
        self.worker.busy = False
        self.worker.read_versions()          # whatever happened, look again
        self._refresh_buttons()

    # ----- settings -----

    def _on_connection(self) -> None:
        self._settings.update_direct = bool(self.connection.currentData())
        self.direct_warning.setVisible(self._settings.update_direct)

    def _verify_tools(self) -> None:
        if self.worker.busy:
            return
        self.verify_button.setEnabled(False)
        self.busy_bar.show()
        self.status.setText(self.tr("Checking the tools…"))
        self.notice.emit(self.tr("Checking the tools…"))
        self.worker.check_tools(self._connection())

    def _on_tools_checked(self, status: dict) -> None:
        if toolsetup.problems(status):
            self.worker.busy = False
            self.verify_button.setEnabled(True)
            self.busy_bar.hide()
            self.status.setText("")
            self.repair_requested.emit(status)
        else:
            self.notice.emit(self.tr("The tools are fine. Looking for newer versions…"))

    def _on_tools_report(self, report) -> None:
        self.worker.busy = False
        self.verify_button.setEnabled(True)
        self.busy_bar.hide()
        self.status.setText("")
        self._versions = report.installed
        self._tools_latest = report.latest
        self._tools_newer = list(report.newer)
        self._show_tools_info()
        todo = report.to_update
        if todo:
            what = ", ".join(f"{n} {report.latest[n]}" if n in report.latest else n
                             for n in todo)
            self.notice.emit(self.tr("The tools are fine. Updates: {}. Click Update tools "
                                     "in the About page.").format(what))
        elif report.lookup_failed:
            self.notice.emit(self.tr("The tools are fine. The check for newer versions "
                                     "didn't work. Try again later."))
        else:
            self.notice.emit(self.tr("The tools are fine and up to date."))
        self._refresh_buttons()

    def _open_tools(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._tools)))
