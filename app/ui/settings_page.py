"""The Settings page, in sections."""

from pathlib import Path

from PySide6.QtCore import QPoint, QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.output import AUDIO_FORMATS, LABELS, VIDEO_FORMATS
from app.infra.settings import Settings
from app.sites.registry import SOURCES
from app.ui.dialogs import ChoiceDialog
from app.ui.downloads_controller import DownloadsController
from app.infra.logging_setup import set_detailed_logging
from app.ui.theme import apply_theme
from app.ui.widgets.choice import Choice
from app.ui.widgets.page_header import PageHeader, add_section
from app.ui.widgets.common import plain_label
from app.ui.widgets.short_warning import ShortWarning


GAP_CHOICES = (10, 15, 20, 30, 45, 60, 90, 120)
PAGE_CHOICES = (5, 10, 15, 20, 30, 50)
_CHOOSE = "__choose__"      # the Choose folder entry of the folder dropdowns


class SettingsPage(QWidget):
    def __init__(
        self, settings: Settings, controller: DownloadsController
    ) -> None:
        super().__init__()
        self._settings = settings
        self._controller = controller
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        page.addWidget(PageHeader(self.tr("Settings")))
        outer = QHBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        page.addLayout(outer, 1)
        self._sections: list[QLabel] = []
        # Quick links: a click scrolls to the section.
        self.nav = QListWidget()
        self.nav.setObjectName("sectionNav")
        self.nav.setFixedWidth(190)
        self.nav.setFrameShape(QFrame.Shape.NoFrame)
        self.nav.currentRowChanged.connect(self._go_to_section)
        outer.addWidget(self.nav)
        scroll = QScrollArea()
        self.scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 6, 28, 22)
        layout.setSpacing(12)

        # ----- Downloads -----
        body = self._section(layout, self.tr("Downloads"))
        folder_title = QLabel(self.tr("Default folder"))
        folder_title.setObjectName("videoTitle")
        body.addWidget(folder_title)
        self.default_boxes: dict[str, Choice] = {}
        grid = QGridLayout()          # one row for each source in the registry
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        for row, source in enumerate(SOURCES):
            box = Choice()
            box.setMinimumWidth(380)
            box.activated.connect(lambda _i, sid=source.id: self._on_default(sid))
            self.default_boxes[source.id] = box
            grid.addWidget(QLabel(source.name), row, 0)
            grid.addWidget(box, row, 1)
        body.addLayout(grid)
        folder_note = plain_label("muted")
        folder_note.setText(self.tr(
            "Where new downloads of each source start. Last used folder "
            "follows the folder you used last for that source. Changing the "
            "folder inside a download only affects that download."))
        body.addWidget(folder_note)

        self.keep_history = QCheckBox(self.tr("Keep download history"))
        self.keep_history.toggled.connect(self._on_keep_history)
        body.addWidget(self.keep_history)
        history_note = plain_label("muted")
        history_note.setText(self.tr(
            "Saved on this PC only. When off, finished downloads leave the list "
            "when you close the app. Unfinished ones are always saved."))
        body.addWidget(history_note)

        self.speed = Choice()
        for kb, name in ((0, self.tr("No limit")), (250, "250 KB/s"),
                         (500, "500 KB/s"), (1000, "1 MB/s"), (2000, "2 MB/s")):
            self.speed.addItem(name, kb)
        self.speed.currentIndexChanged.connect(self._on_speed)
        body.addLayout(self._row(self.tr("Limit download speed"), self.speed))
        speed_note = plain_label("muted")
        speed_note.setText(self.tr(
            "Leaves room for other things on a slow connection. It applies to "
            "the next download that starts."))
        body.addWidget(speed_note)

        self.after_queue = Choice()
        for key, name in (("nothing", self.tr("Do nothing")),
                          ("close", self.tr("Close the app")),
                          ("shutdown", self.tr("Shut down the PC"))):
            self.after_queue.addItem(name, key)
        self.after_queue.currentIndexChanged.connect(self._on_after_queue)
        body.addLayout(self._row(self.tr("When all downloads finish"),
                                 self.after_queue))
        after_note = plain_label("muted")
        after_note.setText(self.tr(
            "Only until you close the app: next time it starts with Do nothing. "
            "Shutting down waits 60 seconds first, and you can cancel."))
        body.addWidget(after_note)

        self.notify = QCheckBox(self.tr("Show a notification when downloads finish or fail"))
        self.notify.toggled.connect(self._on_notify)
        body.addWidget(self.notify)
        notify_note = plain_label("muted")
        notify_note.setText(self.tr(
            "One message when the whole queue is done, and only if the app is "
            "not the window you are using."))
        body.addWidget(notify_note)

        # ----- Formats -----
        body = self._section(layout, self.tr("Formats"))
        self.audio_format = Choice()
        for kind in AUDIO_FORMATS:
            self.audio_format.addItem(LABELS[kind], kind)
        self.audio_format.currentIndexChanged.connect(self._on_audio_format)
        body.addLayout(self._row(self.tr("Audio format"), self.audio_format))
        self.video_format = Choice()
        for kind in VIDEO_FORMATS:
            self.video_format.addItem(LABELS[kind], kind)
        self.video_format.currentIndexChanged.connect(self._on_video_format)
        body.addLayout(self._row(self.tr("Video format"), self.video_format))
        format_note = plain_label("muted")
        format_note.setText(self.tr(
            "What new downloads are saved as. You can change it for each "
            "download. Original keeps the site's own format. Sites with no "
            "audio-only file give MP3 when the audio format is Original."))
        body.addWidget(format_note)

        # ----- Playlists -----
        body = self._section(layout, self.tr("Playlists"))
        self.page_size = Choice()
        for count in PAGE_CHOICES:
            self.page_size.addItem(str(count), count)
        self.page_size.currentIndexChanged.connect(self._on_page_size)
        body.addLayout(self._row(
            self.tr("Videos per page in a playlist"), self.page_size))

        self.details_wait = QCheckBox(self.tr(
            "Wait a few seconds between reading videos' details"))
        self.details_wait.toggled.connect(self._on_details_wait)
        body.addWidget(self.details_wait)
        self.details_warning = ShortWarning(
            self.tr("Reading many videos quickly makes a temporary block more likely."),
            self.tr("In a playlist, \"Read exact qualities and size\" asks the "
                    "website about one video. With this on, the app waits 5 "
                    "seconds after one read before the next one starts. Turn it "
                    "off only if you read a few videos at a time."))
        body.addWidget(self.details_warning)

        # ----- Connection and safety -----
        body = self._section(layout, self.tr("Connection and safety"))
        self.auto_retry = QCheckBox(
            self.tr("Retry downloads automatically after network problems"))
        self.auto_retry.toggled.connect(self._on_auto_retry)
        body.addWidget(self.auto_retry)
        self.retry_warning = ShortWarning(
            self.tr("If a VPN or proxy drops, a retry may expose your IP address."),
            self.tr(
                "Only network, timeout and temporary server errors (502, 503 and "
                "504) during a download are retried: after 15 s, 30 s, 1, 2 and "
                "5 minutes. For YouTube, server errors get at most 2 retries, "
                "after 1 and 5 minutes. Then the download stays paused. Each "
                "retry may contact the website again.\n\n"
                "The app can't tell whether a VPN or proxy has dropped. It never "
                "changes your connection setting, but a retry may then use your "
                "own IP address. Turn this on only if that is safe for you."))
        body.addWidget(self.retry_warning)

        self.direct = QCheckBox(
            self.tr("Use the Direct connection for YouTube by default"))
        self.direct.toggled.connect(self._on_direct)
        body.addWidget(self.direct)
        self.direct_warning = ShortWarning(
            self.tr("Direct may expose your own IP address."),
            self.tr("Direct skips your system proxy or VPN settings, so YouTube "
                    "sees your own IP address. With this on, the YouTube page "
                    "starts with Direct selected. You can still change the "
                    "connection for a single download."))
        body.addWidget(self.direct_warning)

        self.gap = Choice()
        for seconds in GAP_CHOICES:
            self.gap.addItem(self.tr("{} seconds").format(seconds), seconds)
        self.gap.currentIndexChanged.connect(self._on_gap)
        body.addLayout(self._row(
            self.tr("Wait between downloads from the same website"), self.gap))
        self.gap_warning = ShortWarning(
            self.tr("Short waits make a temporary block more likely."),
            self.tr("Websites may block a connection that asks for many videos "
                    "close together. A longer wait is safer, especially for "
                    "playlists."))
        body.addWidget(self.gap_warning)

        # ----- Appearance -----
        body = self._section(layout, self.tr("Appearance"))
        self.theme = Choice()
        for key, name in (("dark", self.tr("Dark")), ("light", self.tr("Light")),
                          ("system", self.tr("System"))):
            self.theme.addItem(name, key)
        self.theme.currentIndexChanged.connect(self._on_appearance)
        body.addLayout(self._row(self.tr("Theme"), self.theme))
        theme_note = plain_label("muted")
        theme_note.setText(self.tr(
            "System follows the Windows setting and changes with it."))
        body.addWidget(theme_note)
        self.text_size = Choice()
        for key, name in (("small", self.tr("Small")), ("normal", self.tr("Normal")),
                          ("large", self.tr("Large"))):
            self.text_size.addItem(name, key)
        self.text_size.currentIndexChanged.connect(self._on_appearance)
        body.addLayout(self._row(self.tr("Text size"), self.text_size))

        # ----- Data -----
        body = self._section(layout, self.tr("Data"))
        data_row = QHBoxLayout()
        data_row.setSpacing(10)
        self.clear_history_button = QPushButton(self.tr("Clear history"))
        self.clear_history_button.clicked.connect(lambda _c=False: self._clear_history())
        data_row.addWidget(self.clear_history_button)
        self.reset_button = QPushButton(self.tr("Reset all settings"))
        self.reset_button.clicked.connect(lambda _c=False: self._reset())
        data_row.addWidget(self.reset_button)
        data_row.addStretch(1)
        body.addLayout(data_row)
        self.detailed_logs = QCheckBox(
            self.tr("Write detailed logs (for troubleshooting)"))
        self.detailed_logs.toggled.connect(self._on_detailed_logs)
        body.addWidget(self.detailed_logs)
        detailed_note = plain_label("muted")
        detailed_note.setText(self.tr(
            "Adds the commands and yt-dlp's own messages to the log. Links and "
            "personal details are removed, but look at a log before sharing "
            "it. Off, only the important lines are written."))
        body.addWidget(detailed_note)
        self.data_note = plain_label("muted")
        self.data_note.setText(self.tr(
            "Neither one touches downloaded files, and unfinished downloads stay."))
        body.addWidget(self.data_note)

        self._end = self.data_note
        # Room below the last section, so every section can be scrolled to the
        # top. It follows the real layout: whenever the content changes (a
        # warning appears, the window is resized) the room is worked out again.
        self._tail = QWidget()
        layout.addWidget(self._tail)
        self._content = content
        self._bottom_margin = layout.contentsMargins().bottom()
        content.installEventFilter(self)
        self.scroll.verticalScrollBar().valueChanged.connect(self._scrolled)
        self._load_values()
        self.nav.setCurrentRow(0)

    def _section(self, layout: QVBoxLayout, title: str) -> QVBoxLayout:
        """Add a section title; returns the layout for the section's content."""
        label, body = add_section(layout, title, first=not self._sections)
        self._sections.append(label)
        self.nav.addItem(title)
        return body

    def _go_to_section(self, row: int) -> None:
        if 0 <= row < len(self._sections):
            self.scroll.verticalScrollBar().setValue(self._sections[row].y())

    def _scrolled(self, value: int) -> None:
        """Highlight the section that is at the top."""
        current = 0
        for index, label in enumerate(self._sections):
            if label.y() <= value + 40:
                current = index
        if self.nav.currentRow() != current:
            self.nav.blockSignals(True)
            self.nav.setCurrentRow(current)
            self.nav.blockSignals(False)

    def _fill_default_boxes(self) -> None:
        """Last used, the recent folders, and a way to choose another."""
        recent = self._settings.existing_recent_folders()
        for source_id, box in self.default_boxes.items():
            chosen = self._settings.default_folder(source_id)
            folders = list(recent)
            if chosen and chosen.casefold() not in (f.casefold() for f in folders):
                folders.insert(0, chosen)
            box.blockSignals(True)
            box.clear()
            box.addItem(self.tr("Last used folder"), "")
            for folder in folders:
                box.addItem(folder, folder)
            box.addItem(self.tr("Choose folder…"), _CHOOSE)
            box.setCurrentIndex(max(0, box.findData(chosen or "")))
            box.blockSignals(False)

    def _on_default(self, source_id: str) -> None:
        box = self.default_boxes[source_id]
        value = box.currentData()
        if value == _CHOOSE:
            chosen = QFileDialog.getExistingDirectory(
                self, self.tr("Choose a default folder"),
                self._settings.default_folder(source_id) or "")
            if chosen:
                self._settings.add_recent_folder(Path(chosen))
                self._settings.set_default_folder(source_id, chosen)
            self._fill_default_boxes()          # shows the folder, or goes back
            return
        self._settings.set_default_folder(source_id, value or None)

    def _on_appearance(self) -> None:
        self._settings.theme = self.theme.currentData()
        self._settings.text_size = self.text_size.currentData()
        self._apply_appearance()

    def _on_speed(self) -> None:
        self._settings.speed_limit = self.speed.currentData()
        self._controller.manager.set_speed_limit(self._settings.speed_limit)

    def _on_after_queue(self) -> None:
        self._settings.after_queue = self.after_queue.currentData()

    def _on_notify(self, on: bool) -> None:
        self._settings.notify = on

    def _on_detailed_logs(self, on: bool) -> None:
        self._settings.detailed_logs = on
        set_detailed_logging(on)

    def _apply_appearance(self) -> None:
        apply_theme(QApplication.instance(), self._settings.theme,
                    self._settings.text_size)

    def _on_direct(self, enabled: bool) -> None:
        self._settings.youtube_remember_direct = enabled
        self.direct_warning.setVisible(enabled)

    def _load_values(self) -> None:
        """Show the saved settings (at the start, and after a reset)."""
        s = self._settings
        widgets = (self.keep_history, self.audio_format, self.video_format,
                   self.page_size, self.details_wait, self.auto_retry, self.gap,
                   self.direct, self.theme, self.text_size, self.speed,
                   self.notify, self.detailed_logs, self.after_queue)
        for widget in widgets:
            widget.blockSignals(True)
        self.direct.setChecked(s.youtube_remember_direct)
        self._fill_default_boxes()
        self.keep_history.setChecked(s.keep_history)
        self._select(self.audio_format, s.audio_format)
        self._select(self.video_format, s.video_format)
        self._select(self.page_size, s.playlist_page_size)
        self.details_wait.setChecked(s.details_wait)
        self.auto_retry.setChecked(s.auto_retry)
        self._select(self.gap, s.gap_seconds)
        self._select(self.speed, s.speed_limit)
        self._select(self.after_queue, s.after_queue)
        self.notify.setChecked(s.notify)
        self.detailed_logs.setChecked(s.detailed_logs)
        self._select(self.theme, s.theme)
        self._select(self.text_size, s.text_size)
        for widget in widgets:
            widget.blockSignals(False)
        self.details_warning.setVisible(not s.details_wait)
        self.direct_warning.setVisible(s.youtube_remember_direct)
        self._update_gap_warning()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's name)
        if watched is self._content and event.type() in (
                QEvent.Type.LayoutRequest, QEvent.Type.Resize):
            QTimer.singleShot(0, self._fit_tail)      # after the layout is done
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit_tail)

    def _fit_tail(self) -> None:
        """Everything from the last section's title down, plus the room, is as
        tall as the visible area: the title can reach the top."""
        last = self._sections[-1]
        end = self._end.mapTo(self._content, QPoint(0, self._end.height())).y()
        used = end + self._bottom_margin - last.y()
        wanted = max(0, self.scroll.viewport().height() - used)
        if wanted != self._tail.height():
            self._tail.setFixedHeight(wanted)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_tail)
        self._fill_default_boxes()      # the recent folders may have changed
        self.after_queue.blockSignals(True)    # a cancelled shutdown went back
        self._select(self.after_queue, self._settings.after_queue)
        self.after_queue.blockSignals(False)
        self.data_note.setText(self.tr(
            "Neither one touches downloaded files, and unfinished downloads stay."))

    def _clear_history(self) -> None:
        manager = self._controller.manager
        if not manager.has_finished:
            self.data_note.setText(self.tr("The history is already empty."))
            return
        dialog = ChoiceDialog(
            self.window(), self.tr("Clear history"),
            self.tr("Remove all finished downloads from the list? Their files "
                    "are kept. Unfinished downloads stay in the list. Press "
                    "Close to keep everything."), "",
            [("clear", self.tr("Clear history"))])
        with self._controller.question():
            dialog.exec()
        if dialog.choice == "clear":
            manager.clear_history()
            self._controller.changed.emit()
            self.data_note.setText(self.tr("The history was cleared."))

    def _reset(self) -> None:
        dialog = ChoiceDialog(
            self.window(), self.tr("Reset all settings"),
            self.tr("Put every setting back to its default? Your downloads, "
                    "history and files are not touched. Press Close to keep "
                    "your settings."), "",
            [("reset", self.tr("Reset settings"))])
        with self._controller.question():
            dialog.exec()
        if dialog.choice == "reset":
            self._settings.reset()
            self._controller.manager.set_keep_history(self._settings.keep_history)
            self._load_values()
            self._apply_appearance()
            self._controller.manager.set_speed_limit(self._settings.speed_limit)
            set_detailed_logging(self._settings.detailed_logs)
            self.data_note.setText(self.tr("Settings were reset."))

    @staticmethod
    def _select(box: Choice, value) -> None:
        index = box.findData(value)
        # A value saved by hand that isn't in the list is shown as the nearest.
        if index < 0:
            index = min(range(box.count()),
                        key=lambda i: abs(box.itemData(i) - value))
        box.setCurrentIndex(index)

    def _row(self, text: str, box: Choice) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel(text))
        row.addWidget(box)
        row.addStretch(1)
        return row

    def _on_gap(self) -> None:
        self._settings.gap_seconds = self.gap.currentData()
        self._update_gap_warning()

    def _update_gap_warning(self) -> None:
        self.gap_warning.setVisible(self.gap.currentData() < 30)

    def _on_details_wait(self, enabled: bool) -> None:
        self._settings.details_wait = enabled
        self.details_warning.setVisible(not enabled)

    def _on_page_size(self) -> None:
        self._settings.playlist_page_size = self.page_size.currentData()

    def _on_auto_retry(self, enabled: bool) -> None:
        self._settings.auto_retry = enabled

    def _on_audio_format(self) -> None:
        self._settings.audio_format = self.audio_format.currentData()

    def _on_video_format(self) -> None:
        self._settings.video_format = self.video_format.currentData()

    def _on_keep_history(self, keep: bool) -> None:
        remove = False
        if not keep and self._controller.manager.has_finished:
            remove = self._ask_remove_history()
        self._controller.manager.set_keep_history(keep, remove_existing=remove)
        self._controller.changed.emit()

    def _ask_remove_history(self) -> bool:
        """Closing the popup keeps the existing entries."""
        dialog = ChoiceDialog(
            self.window(), self.tr("Download history"),
            self.tr("Remove the finished downloads already in the list? Their "
                    "files are kept either way. Press Close to keep the "
                    "entries."), "",
            [("remove", self.tr("Remove them"))])
        with self._controller.question():
            dialog.exec()
        return dialog.choice == "remove"
