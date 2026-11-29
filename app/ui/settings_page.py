"""The Settings page. More options arrive in later milestones."""

from PySide6.QtWidgets import QCheckBox, QLabel, QVBoxLayout, QWidget

from app.infra.settings import Settings
from app.ui.widgets.short_warning import ShortWarning


class SettingsPage(QWidget):
    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self._settings = settings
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

        note = QLabel(self.tr("More settings, including the theme, are coming later."))
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

    def _on_auto_retry(self, enabled: bool) -> None:
        self._settings.auto_retry = enabled
