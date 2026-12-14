"""The screen that gets the tools: on the first start, or when one of them is
missing or damaged. Nothing else in the app works without them."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget)

from app.core.models import ConnectionMode
from app.infra import toolsetup
from app.infra.settings import Settings
from app.infra.tool_sources import APPROX_MB
from app.ui.tools_worker import ToolsWorker
from app.ui.widgets.choice import Choice
from app.ui.widgets.common import plain_label
from app.ui.widgets.short_warning import ShortWarning

MAX_WIDTH = 620


class ToolsSetupPage(QWidget):
    ready = Signal()                 # every tool is in place
    back = Signal()                  # leave the update screen without updating

    def __init__(self, settings: Settings, tools_dir) -> None:
        super().__init__()
        self._settings = settings
        self._todo: list[str] = []
        self._status: dict[str, str] = {}
        self._update_mode = False        # Update tools (else: get or repair)
        self.last_message = ""
        self.worker = ToolsWorker(tools_dir)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished.connect(self._on_finished)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 0, 28, 0)
        outer.addStretch(1)
        holder = QWidget()
        holder.setMaximumWidth(MAX_WIDTH)
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        outer.addWidget(holder, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch(2)

        self.title = QLabel("")
        self.title.setObjectName("pageTitle")
        column.addWidget(self.title)
        self.intro = plain_label()
        column.addWidget(self.intro)

        self._rows: dict[str, tuple[QLabel, QLabel]] = {}
        descriptions = {
            "yt-dlp": self.tr("finds and downloads the videos"),
            "ffmpeg": self.tr("joins video and audio, converts audio"),
            "deno": self.tr("helps yt-dlp read some websites"),
        }
        for name in toolsetup.COMPONENTS:
            row = QHBoxLayout()
            text = QLabel(f"{name} - {descriptions[name]} "
                          + self.tr("(about {} MB)").format(APPROX_MB[name]))
            state = QLabel("")
            row.addWidget(text, 1)
            row.addWidget(state)
            column.addLayout(row)
            self._rows[name] = (text, state)

        self.connection = Choice()
        self.connection.addItem(self.tr("System proxy"), False)
        self.connection.addItem(self.tr("Direct"), True)
        self.connection.setCurrentIndex(1 if settings.update_direct else 0)
        self.connection.currentIndexChanged.connect(self._on_connection)
        conn = QHBoxLayout()
        conn.addWidget(QLabel(self.tr("Connection for the download")))
        conn.addWidget(self.connection)
        conn.addStretch(1)
        column.addLayout(conn)
        self.direct_warning = ShortWarning(
            self.tr("Direct may expose your own IP address."),
            self.tr("Direct skips your system proxy or VPN settings, so GitHub "
                    "sees your own IP address. The tools come only from GitHub, "
                    "never from YouTube."))
        self.direct_warning.setVisible(settings.update_direct)
        column.addWidget(self.direct_warning)

        buttons = QHBoxLayout()
        self.start_button = QPushButton("")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(lambda _c=False: self._start())
        self.stop_button = QPushButton(self.tr("Stop"))
        self.stop_button.clicked.connect(lambda _c=False: self._stop())
        self.stop_button.hide()
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        self.back_button = QPushButton(self.tr("Back"))
        self.back_button.clicked.connect(lambda _c=False: self.back.emit())
        self.back_button.hide()
        buttons.addWidget(self.back_button)
        buttons.addStretch(1)
        column.addLayout(buttons)

        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.hide()
        column.addWidget(self.bar)
        self.message = plain_label("muted")
        column.addWidget(self.message)

    # ----- showing the state -----

    def show_problems(self, status: dict[str, str]) -> None:
        """Show what is missing or damaged. Called at the start and by the check."""
        self._status = status
        self._update_mode = False
        self.back_button.hide()
        self._todo = toolsetup.problems(status)
        first_time = all(status.get(n) == toolsetup.MISSING for n in toolsetup.COMPONENTS)
        self.title.setText(self.tr("Get the tools") if first_time
                           else self.tr("Repair the tools"))
        total = sum(APPROX_MB[n] for n in self._todo)
        if first_time:
            self.intro.setText(self.tr(
                "Video Downloader needs three free tools. They are not part of the "
                "installer, so they are downloaded once, from their official pages "
                "on GitHub (about {} MB). Each file is checked against the checksum "
                "published with it. Nothing else works until this is done.").format(total))
        else:
            self.intro.setText(self.tr(
                "Some tools are missing or damaged. Only those are downloaded again "
                "(about {} MB). Your settings and downloads are not touched.").format(total))
        names = {toolsetup.OK: self.tr("Ready"), toolsetup.MISSING: self.tr("Needed"),
                 toolsetup.DAMAGED: self.tr("Damaged")}
        for name, (_text, state) in self._rows.items():
            state.setText(names[status.get(name, toolsetup.OK)])
        self._idle(self.tr("Download the tools") if first_time else self.tr("Repair"))
        self.message.setText("")

    def show_update(self, components: list[str]) -> None:
        """Update tools: only these (ffmpeg and/or deno) are downloaded."""
        self._update_mode = True
        self._status = {}
        self._todo = list(components)
        self.title.setText(self.tr("Update the tools"))
        total = sum(APPROX_MB[n] for n in self._todo)
        self.intro.setText(self.tr(
            "The newer versions come from the official pages on GitHub (about {} MB) "
            "and are checked against their published checksums. The versions you "
            "have now are saved first, so Restore tools in About can put them back. "
            "Your settings and downloads are not touched.").format(total))
        for name, (_text, state) in self._rows.items():
            state.setText(self.tr("Update") if name in self._todo else self.tr("Not changed"))
        self._idle(self.tr("Update tools"))
        self.back_button.show()
        self.message.setText("")

    def _idle(self, button_text: str) -> None:
        self.start_button.setText(button_text)
        self.start_button.setEnabled(True)
        self.start_button.show()
        self.stop_button.hide()
        self.connection.setEnabled(True)
        self.bar.hide()

    # ----- doing it -----

    def _on_connection(self) -> None:
        self._settings.update_direct = bool(self.connection.currentData())
        self.direct_warning.setVisible(self._settings.update_direct)

    def _start(self) -> None:
        if self.worker.busy or not self._todo:
            return
        mode = (ConnectionMode.DIRECT if self._settings.update_direct
                else ConnectionMode.SYSTEM_PROXY)
        self.start_button.hide()
        self.back_button.hide()
        self.stop_button.show()
        self.stop_button.setEnabled(True)
        self.connection.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.message.setText(self.tr("Starting…"))
        self.worker.start(self._todo, mode, update=self._update_mode)

    def _stop(self) -> None:
        self.stop_button.setEnabled(False)
        self.message.setText(self.tr("Stopping…"))
        self.worker.cancel()

    def _on_progress(self, component: str, done, total) -> None:
        if total == -1:
            self.bar.setRange(0, 0)
            self.message.setText(self.tr("Installing {}…").format(component))
            return
        if total and total > 0:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(done * 1000 / total))
            self.message.setText(self.tr("Downloading {}: {} of {} MB").format(
                component, done // 2**20, total // 2**20))
        else:
            self.bar.setRange(0, 0)
            self.message.setText(self.tr("Downloading {}: {} MB").format(
                component, done // 2**20))

    def _on_finished(self, ok: bool, message: str) -> None:
        if ok:
            self.last_message = message if self._update_mode else ""
            self.message.setText(self.tr("Done."))
            self.ready.emit()
            return
        if self._update_mode:
            stopped = message.startswith("Stopped")
            self._idle(self.tr("Continue") if stopped else self.tr("Try again"))
            self.back_button.show()
            self.message.setText(message)
            return
        # Look again: some of the tools may be in place now.
        status = toolsetup.check_tools(self.worker._tools)
        self.show_problems(status)
        stopped = message.startswith("Stopped")
        self.start_button.setText(self.tr("Continue") if stopped else self.tr("Try again"))
        self.message.setText(message)
