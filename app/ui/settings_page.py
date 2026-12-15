"""The Settings page, in sections."""

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QListWidget,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.output import AUDIO_FORMATS, LABELS, VIDEO_FORMATS
from app import i18n
from app.infra import autostart
from app.infra.settings import Settings
from app.sites.registry import SOURCES
from app.ui.dialogs import ChoiceDialog
from app.ui.downloads_controller import DownloadsController
from app.infra.logging_setup import set_detailed_logging
from app.ui.theme import apply_theme, notifier
from app.ui.widgets.choice import Choice
from app.ui.widgets.setting_row import SettingRow, StepSlider
from app.ui.widgets.page_header import PageHeader, add_section
from app.ui.widgets.common import flush_layouts, plain_label
from app.ui.widgets.short_warning import ShortWarning

log = logging.getLogger(__name__)


MAX_WIDTH = 0               # 0: the rows use the whole width
_CHOOSE = "__choose__"      # the Choose folder entry of the folder dropdowns


class SettingsPage(QWidget):
    restart_requested = Signal()      # the person chose "Restart now" after a language change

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
        self._tail_timer = QTimer(self)      # measures once the layout is quiet
        self._tail_timer.setSingleShot(True)
        self._tail_timer.setInterval(120)
        self._tail_timer.timeout.connect(self._fit_tail)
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
        folder_title.setContentsMargins(10, 4, 0, 4)
        body.addWidget(folder_title)
        self.default_boxes: dict[str, Choice] = {}
        for source in SOURCES:        # one row for each source in the registry
            box = Choice()
            box.setMinimumWidth(380)
            box.activated.connect(lambda _i, sid=source.id: self._on_default(sid))
            self.default_boxes[source.id] = box
            body.addWidget(SettingRow(source.name, box))
        folder_note = plain_label("muted")
        folder_note.setContentsMargins(10, 6, 0, 4)
        folder_note.setText(self.tr(
            "Where new downloads of each source start. Last used folder "
            "follows the folder you used last for that source. Changing the "
            "folder inside a download only affects that download."))
        body.addWidget(folder_note)

        self.parallel = StepSlider([(n, str(n)) for n in (1, 2, 3)])
        self.parallel.changed.connect(self._on_parallel)
        body.addWidget(SettingRow(
            self.tr("Downloads at the same time"), self.parallel, self.tr(
                "More than one can speed things up on a fast connection. "
                "Lowering it never stops a running download: it only keeps "
                "new ones waiting.")))

        self.speed = StepSlider(
            [(kb, f"{kb} KB/s") for kb in range(300, 1000, 100)]
            + [(kb, f"{kb / 1000:g} MB/s") for kb in range(1000, 2001, 100)]
            + [(0, self.tr("No limit"))])
        self.speed.changed.connect(self._on_speed)
        body.addWidget(SettingRow(self.tr("Limit download speed"), self.speed, self.tr(
            "Leaves room for other things on a slow connection. The limit "
            "applies to each download, so 2 downloads at 300 KB/s use "
            "600 KB/s. It applies to the next download that starts.")))

        # ----- Preferences -----
        body = self._section(layout, self.tr("Preferences"))
        self.language = self._choice(
            tuple(i18n.LANGUAGES.items()), self._on_language)
        body.addWidget(SettingRow(
            self.tr("Language"), self.language, self.tr(
                "The app asks to restart to change the language.")))
        self.after_queue = self._choice(
            (("nothing", self.tr("Do nothing")), ("close", self.tr("Close the app")),
             ("shutdown", self.tr("Shut down the PC"))), self._on_after_queue)
        body.addWidget(SettingRow(
            self.tr("When all downloads finish"), self.after_queue, self.tr(
                "Only until you close the app: next time it starts with Do "
                "nothing. Shutting down waits 60 seconds first, and you can "
                "cancel.")))

        self.notify = QCheckBox()
        self.notify.toggled.connect(self._on_notify)
        body.addWidget(SettingRow(
            self.tr("Show a notification when downloads finish or fail"),
            self.notify, self.tr(
                "One message when the whole queue is done, and only if the app "
                "is not the window you are using.")))

        self.autostart = QCheckBox()
        self.autostart.toggled.connect(self._on_autostart)
        self.autostart_row = SettingRow(
            self.tr("Start Video Downloader when I sign in to Windows"),
            self.autostart, self.tr(
                "It opens in the notification area (the tray) without a window. "
                "Nothing downloads until you start it. Works in the installed "
                "app only."))
        self.autostart.setEnabled(autostart.available())
        if not autostart.available():
            self.autostart.setToolTip(self.tr(
                "Only the installed app can start with Windows."))
        body.addWidget(self.autostart_row)

        self.keep_history = QCheckBox()
        self.keep_history.toggled.connect(self._on_keep_history)
        body.addWidget(SettingRow(
            self.tr("Keep download history"), self.keep_history, self.tr(
                "Saved on this PC only. When off, finished downloads leave the "
                "list when you close the app. Unfinished ones are always saved.")))

        # ----- Formats -----
        body = self._section(layout, self.tr("Formats"))
        self.audio_format = self._choice(
            [(kind, LABELS[kind]) for kind in AUDIO_FORMATS], self._on_audio_format)
        body.addWidget(SettingRow(self.tr("Audio format"), self.audio_format))
        self.video_format = self._choice(
            [(kind, LABELS[kind]) for kind in VIDEO_FORMATS], self._on_video_format)
        body.addWidget(SettingRow(self.tr("Video format"), self.video_format))
        format_note = plain_label("muted")
        format_note.setContentsMargins(10, 6, 0, 4)
        format_note.setText(self.tr(
            "What new downloads are saved as. You can change it for each "
            "download. Original keeps the site's own format. Sites with no "
            "audio-only file give MP3 when the audio format is Original."))
        body.addWidget(format_note)

        # ----- Playlists -----
        body = self._section(layout, self.tr("Playlists"))
        self.page_size = StepSlider(
            [(n, self.tr("{} videos").format(n)) for n in range(5, 51, 5)])
        self.page_size.changed.connect(self._on_page_size)
        body.addWidget(SettingRow(
            self.tr("Videos per page in a playlist"), self.page_size))

        self.details_wait = QCheckBox()
        self.details_wait.toggled.connect(self._on_details_wait)
        self.details_warning = ShortWarning(
            self.tr("Reading many videos quickly makes a temporary block more likely."),
            self.tr("In a playlist, \"Read exact qualities and size\" asks the "
                    "website about one video. With this on, the app waits 5 "
                    "seconds after one read before the next one starts. Turn it "
                    "off only if you read a few videos at a time."))
        body.addWidget(SettingRow(
            self.tr("Wait a few seconds between reading videos' details"),
            self.details_wait, extras=(self.details_warning,)))

        # ----- Connection and safety -----
        body = self._section(layout, self.tr("Connection and safety"))
        self.auto_retry = QCheckBox()
        self.auto_retry.toggled.connect(self._on_auto_retry)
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
        body.addWidget(SettingRow(
            self.tr("Retry downloads automatically after network problems"),
            self.auto_retry, extras=(self.retry_warning,)))

        self.direct = QCheckBox()
        self.direct.toggled.connect(self._on_direct)
        self.direct_warning = ShortWarning(
            self.tr("Direct may expose your own IP address."),
            self.tr("Direct skips your system proxy or VPN settings, so YouTube "
                    "sees your own IP address. With this on, the YouTube page "
                    "starts with Direct selected. You can still change the "
                    "connection for a single download."))
        body.addWidget(SettingRow(
            self.tr("Use the Direct connection for YouTube by default"),
            self.direct, extras=(self.direct_warning,)))

        self.gap = StepSlider(
            [(n, self.tr("Off") if n == 0 else self.tr("{} s").format(n))
             for n in range(0, 56, 5)])
        self.gap.changed.connect(self._on_gap)
        self.gap_warning = ShortWarning(
            self.tr("Short waits make a temporary block more likely."),
            self.tr("Websites may block a connection that asks for many videos "
                    "close together. A longer wait is safer, especially for "
                    "playlists."))
        body.addWidget(SettingRow(
            self.tr("Wait between downloads from the same website"),
            self.gap, extras=(self.gap_warning,)))

        # ----- Appearance -----
        body = self._section(layout, self.tr("Appearance"))
        self.theme = self._choice(
            (("dark", self.tr("Dark")), ("light", self.tr("Light")),
             ("system", self.tr("System"))), self._on_appearance)
        body.addWidget(SettingRow(self.tr("Theme"), self.theme, self.tr(
            "System follows the Windows setting and changes with it.")))
        self.text_size = self._choice(
            (("small", self.tr("Small")), ("normal", self.tr("Normal")),
             ("large", self.tr("Large"))), self._on_appearance)
        body.addWidget(SettingRow(self.tr("Text size"), self.text_size))

        # ----- Updates -----
        body = self._section(layout, self.tr("Updates"))
        self.auto_update = QCheckBox()
        self.auto_update.toggled.connect(self._on_auto_update)
        body.addWidget(SettingRow(
            self.tr("Check for updates automatically"), self.auto_update, self.tr(
                "Looks for a newer version of the app and of yt-dlp a few "
                "seconds after the app starts, when it is due. It only "
                "checks and tells you: nothing is installed without you. It "
                "uses the connection chosen in About.")))
        self.update_gap = self._choice(
            tuple((key, self.tr(label)) for key, label in (
                ("day", "Once a day"), ("week", "Once a week"),
                ("month", "Once a month"))), self._on_update_gap)
        self.update_gap_row = SettingRow(self.tr("How often"), self.update_gap)
        body.addWidget(self.update_gap_row)

        # ----- Data -----
        body = self._section(layout, self.tr("Data"))
        self.clear_history_button = QPushButton(self.tr("Clear history"))
        self.clear_history_button.clicked.connect(lambda _c=False: self._clear_history())
        body.addWidget(SettingRow(
            self.tr("Download history"), self.clear_history_button))
        self.reset_button = QPushButton(self.tr("Reset all settings"))
        self.reset_button.clicked.connect(lambda _c=False: self._reset())
        body.addWidget(SettingRow(self.tr("Settings"), self.reset_button))
        self.detailed_logs = QCheckBox()
        self.detailed_logs.toggled.connect(self._on_detailed_logs)
        body.addWidget(SettingRow(
            self.tr("Write detailed logs (for troubleshooting)"),
            self.detailed_logs, self.tr(
                "Adds the commands and yt-dlp's own messages to the log. Links "
                "and personal details are removed, but look at a log before "
                "sharing it. Off, only the important lines are written.")))
        self.data_note = plain_label("muted")
        self.data_note.setContentsMargins(10, 6, 0, 4)
        self.data_note.setText(self.tr(
            "Neither one touches downloaded files, and unfinished downloads stay."))
        body.addWidget(self.data_note)

        # Room below the last section, so every section can be scrolled to the
        # top. It depends only on the last section's height and the window's
        # height, so it is measured when the page is shown, when the window
        # changes size, and when the text size or theme changes: never when a
        # warning above opens or closes (measuring then, with half updated
        # positions, gave the wrong room and made the page jump).
        self._end = self.data_note
        self._tail = QWidget()
        layout.addWidget(self._tail)
        # A stretch takes any extra height. For a moment after a warning
        # closes the page is taller than its new layout; without this the
        # extra height was shared among the rows (they spread, then came back).
        layout.addStretch(1)
        self._content = content
        self._bottom_margin = layout.contentsMargins().bottom()
        notifier.changed.connect(self._tail_timer.start)    # text size, theme
        self.scroll.verticalScrollBar().valueChanged.connect(self._scrolled)
        self._load_values()
        self.nav.setCurrentRow(0)

    def _section(self, layout: QVBoxLayout, title: str) -> QVBoxLayout:
        """Add a section title; returns the layout for the section's content."""
        label, body = add_section(layout, title, first=not self._sections,
                                  max_width=MAX_WIDTH, spacing=0)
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

    def _on_speed(self, kb: int) -> None:
        self._settings.speed_limit = kb
        self._controller.manager.set_speed_limit(self._settings.speed_limit)

    def _on_parallel(self, count: int) -> None:
        self._settings.parallel_downloads = count
        self._controller.start_next()      # a raised number starts more now

    def _on_after_queue(self) -> None:
        self._settings.after_queue = self.after_queue.currentData()

    def _on_language(self) -> None:
        code = self.language.currentData()
        if code == self._settings.language:
            return
        self._settings.language = code
        # The question is shown in the language that is running now.
        box = QMessageBox(self)
        box.setWindowTitle(self.tr("Language"))
        box.setText(self.tr("The new language starts after a restart. Restart "
                            "the app now?"))
        now = box.addButton(self.tr("Restart now"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self.tr("Later"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is now:
            self.restart_requested.emit()

    def _on_auto_update(self, on: bool) -> None:
        self._settings.auto_update_check = on
        self.update_gap_row.setVisible(on)

    def _on_update_gap(self) -> None:
        self._settings.update_gap = self.update_gap.currentData()

    def _on_autostart(self, on: bool) -> None:
        self._settings.start_with_windows = on
        self._apply_autostart()

    def _apply_autostart(self) -> None:
        if not autostart.available():
            return
        try:
            autostart.apply(autostart.WindowsRunValue(),
                            Path(sys.executable), self._settings.start_with_windows)
        except OSError:
            log.warning("Start with Windows could not be changed", exc_info=True)

    def _on_notify(self, on: bool) -> None:
        self._settings.notify = on

    def _on_detailed_logs(self, on: bool) -> None:
        self._settings.detailed_logs = on
        set_detailed_logging(on)

    def _apply_appearance(self) -> None:
        apply_theme(QApplication.instance(), self._settings.theme,
                    self._settings.text_size)

    def _show_warning(self, warning: ShortWarning, visible: bool) -> None:
        warning.setVisible(visible)
        if self.isVisible():
            flush_layouts()

    def _on_direct(self, enabled: bool) -> None:
        self._settings.youtube_remember_direct = enabled
        self._show_warning(self.direct_warning, enabled)

    def _load_values(self) -> None:
        """Show the saved settings (at the start, and after a reset)."""
        s = self._settings
        widgets = (self.keep_history, self.audio_format, self.video_format,
                   self.page_size, self.details_wait, self.auto_retry, self.gap,
                   self.direct, self.theme, self.text_size, self.speed, self.parallel,
                   self.notify, self.detailed_logs, self.after_queue,
                   self.autostart, self.auto_update, self.update_gap, self.language)
        for widget in widgets:
            widget.blockSignals(True)
        self.direct.setChecked(s.youtube_remember_direct)
        self._fill_default_boxes()
        self.keep_history.setChecked(s.keep_history)
        self._select(self.audio_format, s.audio_format)
        self._select(self.video_format, s.video_format)
        self.page_size.set_value(s.playlist_page_size)
        self.details_wait.setChecked(s.details_wait)
        self.auto_retry.setChecked(s.auto_retry)
        self.gap.set_value(s.gap_seconds)
        self.speed.set_value(s.speed_limit)
        self.parallel.set_value(s.parallel_downloads)
        self._select(self.after_queue, s.after_queue)
        self.notify.setChecked(s.notify)
        self.autostart.setChecked(s.start_with_windows)
        self._select(self.language, s.language)
        self.auto_update.setChecked(s.auto_update_check)
        self._select(self.update_gap, s.update_gap)
        self.update_gap_row.setVisible(s.auto_update_check)
        self.detailed_logs.setChecked(s.detailed_logs)
        self._select(self.theme, s.theme)
        self._select(self.text_size, s.text_size)
        for widget in widgets:
            widget.blockSignals(False)
        self._show_warning(self.details_warning, not s.details_wait)
        self._show_warning(self.direct_warning, s.youtube_remember_direct)
        self._update_gap_warning()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._tail_timer.start()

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
        self._tail_timer.start()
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
            self._apply_autostart()
            self._apply_appearance()
            self._controller.manager.set_speed_limit(self._settings.speed_limit)
            set_detailed_logging(self._settings.detailed_logs)
            self.data_note.setText(self.tr("Settings were reset."))
            self._tail_timer.start()

    @staticmethod
    def _select(box: Choice, value) -> None:
        index = box.findData(value)
        # A value saved by hand that isn't in the list is shown as the nearest.
        if index < 0:
            index = min(range(box.count()),
                        key=lambda i: abs(box.itemData(i) - value))
        box.setCurrentIndex(index)

    def _choice(self, items, on_change) -> Choice:
        box = Choice()
        box.setMinimumWidth(200)
        for key, name in items:
            box.addItem(name, key)
        box.currentIndexChanged.connect(on_change)
        return box

    def _on_gap(self, seconds: int) -> None:
        self._settings.gap_seconds = seconds
        self._update_gap_warning()

    def _update_gap_warning(self) -> None:
        self._show_warning(self.gap_warning, self.gap.value() < 10)

    def _on_details_wait(self, enabled: bool) -> None:
        self._settings.details_wait = enabled
        self._show_warning(self.details_warning, not enabled)

    def _on_page_size(self, count: int) -> None:
        self._settings.playlist_page_size = count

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
