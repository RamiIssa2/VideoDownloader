"""The Settings page. More options arrive in later milestones."""

from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from app.infra.settings import Settings
from app.ui.dialogs import ChoiceDialog
from app.ui.downloads_controller import DownloadsController
from app.ui.widgets.common import plain_label
from app.ui.widgets.short_warning import ShortWarning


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

        self.audio_mp3 = QCheckBox(self.tr("Save audio-only downloads as MP3"))
        self.audio_mp3.setChecked(settings.audio_mp3)
        self.audio_mp3.toggled.connect(self._on_audio_mp3)
        layout.addWidget(self.audio_mp3)
        audio_note = plain_label("muted")
        audio_note.setText(self.tr(
            "Converts the sound to MP3 at the best quality (about 245 kbps), "
            "which takes a few seconds. When off, the site's own audio format "
            "is kept (for example .opus from YouTube). Sites with no "
            "audio-only file always give MP3."))
        layout.addWidget(audio_note)

        note = QLabel(self.tr("More settings, including the theme, are coming later."))
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

    def _on_auto_retry(self, enabled: bool) -> None:
        self._settings.auto_retry = enabled

    def _on_audio_mp3(self, enabled: bool) -> None:
        self._settings.audio_mp3 = enabled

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
