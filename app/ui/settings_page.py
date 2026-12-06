"""The Settings page, in sections."""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.output import AUDIO_FORMATS, LABELS, VIDEO_FORMATS
from app.infra.settings import Settings
from app.ui.dialogs import ChoiceDialog
from app.ui.downloads_controller import DownloadsController
from app.ui.widgets.choice import Choice
from app.ui.widgets.common import plain_label
from app.ui.widgets.short_warning import ShortWarning


GAP_CHOICES = (10, 15, 20, 30, 45, 60, 90, 120)
PAGE_CHOICES = (5, 10, 15, 20, 30, 50)


class SettingsPage(QWidget):
    settings_reset = Signal()      # the pages that keep settings in view reload

    def __init__(
        self, settings: Settings, controller: DownloadsController
    ) -> None:
        super().__init__()
        self._settings = settings
        self._controller = controller
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(12)
        heading = QLabel(self.tr("Settings"))
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)

        # ----- Downloads -----
        self._section(layout, self.tr("Downloads"))
        self.folder = QLineEdit()
        self.folder.setReadOnly(True)
        browse = QPushButton(self.tr("Choose…"))
        browse.clicked.connect(lambda _c=False: self._browse())
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        folder_row.addWidget(QLabel(self.tr("Download folder")))
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(browse)
        layout.addLayout(folder_row)
        folder_note = plain_label("muted")
        folder_note.setText(self.tr(
            "New downloads start in this folder. It also changes when you "
            "choose another folder for a download."))
        layout.addWidget(folder_note)

        self.keep_history = QCheckBox(self.tr("Keep download history"))
        self.keep_history.toggled.connect(self._on_keep_history)
        layout.addWidget(self.keep_history)
        history_note = plain_label("muted")
        history_note.setText(self.tr(
            "Saved on this PC only. When off, finished downloads leave the list "
            "when you close the app. Unfinished ones are always saved."))
        layout.addWidget(history_note)

        # ----- Formats -----
        self._section(layout, self.tr("Formats"))
        self.audio_format = Choice()
        for kind in AUDIO_FORMATS:
            self.audio_format.addItem(LABELS[kind], kind)
        self.audio_format.currentIndexChanged.connect(self._on_audio_format)
        layout.addLayout(self._row(self.tr("Audio format"), self.audio_format))
        self.video_format = Choice()
        for kind in VIDEO_FORMATS:
            self.video_format.addItem(LABELS[kind], kind)
        self.video_format.currentIndexChanged.connect(self._on_video_format)
        layout.addLayout(self._row(self.tr("Video format"), self.video_format))
        format_note = plain_label("muted")
        format_note.setText(self.tr(
            "What new downloads are saved as. You can change it for each "
            "download. Original keeps the site's own format. Sites with no "
            "audio-only file give MP3 when the audio format is Original."))
        layout.addWidget(format_note)

        # ----- Playlists -----
        self._section(layout, self.tr("Playlists"))
        self.page_size = Choice()
        for count in PAGE_CHOICES:
            self.page_size.addItem(str(count), count)
        self.page_size.currentIndexChanged.connect(self._on_page_size)
        layout.addLayout(self._row(
            self.tr("Videos per page in a playlist"), self.page_size))

        self.details_wait = QCheckBox(self.tr(
            "Wait a few seconds between reading videos' details"))
        self.details_wait.toggled.connect(self._on_details_wait)
        layout.addWidget(self.details_wait)
        self.details_warning = ShortWarning(
            self.tr("Reading many videos quickly makes a temporary block more likely."),
            self.tr("In a playlist, \"Read exact qualities and size\" asks the "
                    "website about one video. With this on, the app waits 5 "
                    "seconds after one read before the next one starts. Turn it "
                    "off only if you read a few videos at a time."))
        layout.addWidget(self.details_warning)

        # ----- Connection and safety -----
        self._section(layout, self.tr("Connection and safety"))
        self.auto_retry = QCheckBox(
            self.tr("Retry downloads automatically after network problems"))
        self.auto_retry.toggled.connect(self._on_auto_retry)
        layout.addWidget(self.auto_retry)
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
        layout.addWidget(self.retry_warning)

        self.gap = Choice()
        for seconds in GAP_CHOICES:
            self.gap.addItem(self.tr("{} seconds").format(seconds), seconds)
        self.gap.currentIndexChanged.connect(self._on_gap)
        layout.addLayout(self._row(
            self.tr("Wait between downloads from the same website"), self.gap))
        self.gap_warning = ShortWarning(
            self.tr("Short waits make a temporary block more likely."),
            self.tr("Websites may block a connection that asks for many videos "
                    "close together. A longer wait is safer, especially for "
                    "playlists."))
        layout.addWidget(self.gap_warning)

        # ----- Data -----
        self._section(layout, self.tr("Data"))
        data_row = QHBoxLayout()
        data_row.setSpacing(10)
        self.clear_history_button = QPushButton(self.tr("Clear history"))
        self.clear_history_button.clicked.connect(lambda _c=False: self._clear_history())
        data_row.addWidget(self.clear_history_button)
        self.reset_button = QPushButton(self.tr("Reset all settings"))
        self.reset_button.clicked.connect(lambda _c=False: self._reset())
        data_row.addWidget(self.reset_button)
        data_row.addStretch(1)
        layout.addLayout(data_row)
        self.data_note = plain_label("muted")
        self.data_note.setText(self.tr(
            "Neither one touches downloaded files, and unfinished downloads stay."))
        layout.addWidget(self.data_note)

        note = QLabel(self.tr("More settings, including the theme, are coming later."))
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        self._load_values()

    def _section(self, layout: QVBoxLayout, title: str) -> None:
        label = QLabel(title)
        label.setObjectName("sectionTitle")
        layout.addWidget(label)

    def _load_values(self) -> None:
        """Show the saved settings (at the start, and after a reset)."""
        s = self._settings
        widgets = (self.keep_history, self.audio_format, self.video_format,
                   self.page_size, self.details_wait, self.auto_retry, self.gap)
        for widget in widgets:
            widget.blockSignals(True)
        self.folder.setText(str(s.download_folder))
        self.keep_history.setChecked(s.keep_history)
        self._select(self.audio_format, s.audio_format)
        self._select(self.video_format, s.video_format)
        self._select(self.page_size, s.playlist_page_size)
        self.details_wait.setChecked(s.details_wait)
        self.auto_retry.setChecked(s.auto_retry)
        self._select(self.gap, s.gap_seconds)
        for widget in widgets:
            widget.blockSignals(False)
        self.details_warning.setVisible(not s.details_wait)
        self._update_gap_warning()

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Choose a download folder"), self.folder.text())
        if chosen:
            self._settings.download_folder = Path(chosen)
            self.folder.setText(chosen)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().showEvent(event)
        # The folder also changes from the download pages.
        self.folder.setText(str(self._settings.download_folder))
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
            self.settings_reset.emit()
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
