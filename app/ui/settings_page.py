"""The Settings page. More options arrive in later milestones."""

from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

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
    def __init__(
        self, settings: Settings, controller: DownloadsController
    ) -> None:
        super().__init__()
        self._settings = settings
        self._controller = controller
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(12)
        heading = QLabel(self.tr("Settings"))
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)

        self.auto_retry = QCheckBox(
            self.tr("Retry downloads automatically after network problems"))
        self.auto_retry.setChecked(settings.auto_retry)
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

        self.keep_history = QCheckBox(self.tr("Keep download history"))
        self.keep_history.setChecked(settings.keep_history)
        self.keep_history.toggled.connect(self._on_keep_history)
        layout.addWidget(self.keep_history)
        history_note = plain_label("muted")
        history_note.setText(self.tr(
            "Saved on this PC only. When off, finished downloads leave the list "
            "when you close the app. Unfinished ones are always saved."))
        layout.addWidget(history_note)

        self.audio_format = Choice()
        for kind in AUDIO_FORMATS:
            self.audio_format.addItem(LABELS[kind], kind)
        self._select(self.audio_format, settings.audio_format)
        self.audio_format.currentIndexChanged.connect(self._on_audio_format)
        layout.addLayout(self._row(self.tr("Audio format"), self.audio_format))
        self.video_format = Choice()
        for kind in VIDEO_FORMATS:
            self.video_format.addItem(LABELS[kind], kind)
        self._select(self.video_format, settings.video_format)
        self.video_format.currentIndexChanged.connect(self._on_video_format)
        layout.addLayout(self._row(self.tr("Video format"), self.video_format))
        format_note = plain_label("muted")
        format_note.setText(self.tr(
            "What new downloads are saved as. You can change it for each "
            "download. Original keeps the site's own format. Sites with no "
            "audio-only file give MP3 when the audio format is Original."))
        layout.addWidget(format_note)

        advanced = QLabel(self.tr("Advanced"))
        advanced.setObjectName("sectionTitle")
        layout.addWidget(advanced)

        self.gap = Choice()
        for seconds in GAP_CHOICES:
            self.gap.addItem(self.tr("{} seconds").format(seconds), seconds)
        self._select(self.gap, settings.gap_seconds)
        self.gap.currentIndexChanged.connect(self._on_gap)
        layout.addLayout(self._row(
            self.tr("Wait between downloads from the same website"), self.gap))
        self.gap_warning = ShortWarning(
            self.tr("Short waits make a temporary block more likely."),
            self.tr("Websites may block a connection that asks for many videos "
                    "close together. A longer wait is safer, especially for "
                    "playlists."))
        layout.addWidget(self.gap_warning)
        self._update_gap_warning()

        self.details_wait = QCheckBox(self.tr(
            "Wait a few seconds between reading videos' details"))
        self.details_wait.setChecked(settings.details_wait)
        self.details_wait.toggled.connect(self._on_details_wait)
        layout.addWidget(self.details_wait)
        self.details_warning = ShortWarning(
            self.tr("Reading many videos quickly makes a temporary block more likely."),
            self.tr("In a playlist, \"Read exact qualities and size\" asks the "
                    "website about one video. With this on, the app waits 5 "
                    "seconds after one read before the next one starts. Turn it "
                    "off only if you read a few videos at a time."))
        layout.addWidget(self.details_warning)
        self.details_warning.setVisible(not settings.details_wait)

        self.page_size = Choice()
        for count in PAGE_CHOICES:
            self.page_size.addItem(str(count), count)
        self._select(self.page_size, settings.playlist_page_size)
        self.page_size.currentIndexChanged.connect(self._on_page_size)
        layout.addLayout(self._row(
            self.tr("Videos per page in a playlist"), self.page_size))

        note = QLabel(self.tr("More settings, including the theme, are coming later."))
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

    @staticmethod
    def _select(box: Choice, value: int) -> None:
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
