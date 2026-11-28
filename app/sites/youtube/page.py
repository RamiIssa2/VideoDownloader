"""The YouTube page. Change its layout and options here."""

from PySide6.QtWidgets import QCheckBox, QVBoxLayout

from app.core.models import ConnectionMode
from app.core.session import State
from app.ui.download_flow import DownloadFlowPage


class YouTubePage(DownloadFlowPage):
    link_placeholder = "Paste a YouTube link"

    def build_layout(self, layout: QVBoxLayout) -> None:
        self.remember_direct = QCheckBox(self.tr("Remember Direct for YouTube"))
        self.remember_direct.setChecked(self._settings.youtube_remember_direct)
        self.remember_direct.toggled.connect(self._on_remember_toggled)
        self.advanced.form.addRow(self.remember_direct)

        layout.addWidget(self.link_bar)
        layout.addWidget(self.advanced)
        layout.addWidget(self.notice)
        layout.addWidget(self.video_info)
        layout.addWidget(self.format_options)
        layout.addWidget(self.destination)
        layout.addWidget(self.action_row)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addStretch(1)

    def _update_view(self) -> None:
        super()._update_view()
        # Like the connection box, it can't change during a fetch or download.
        self.remember_direct.setEnabled(not self.locked)

    def activated(self) -> None:
        # Only before details are read: never disturb a later stage.
        if (self._settings.youtube_remember_direct
                and self._session.state is State.IDLE):
            self.advanced.set_mode(ConnectionMode.DIRECT)
            self._set_notice(self.tr(
                "Direct is selected because you chose to remember it for YouTube. "
                "Your own IP address may be visible. You can change this in "
                "Advanced settings."))

    def _on_remember_toggled(self, checked: bool) -> None:
        self._settings.youtube_remember_direct = checked
        if checked:
            # The warning stays next to the box while Direct is selected.
            self.advanced.set_mode(ConnectionMode.DIRECT)
        else:
            self._set_notice("")
