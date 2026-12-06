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
        layout.addWidget(self.playlist_panel)
        layout.addWidget(self.format_options)
        layout.addWidget(self.destination)
        layout.addWidget(self.action_row)
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        layout.addWidget(self.error)
        layout.addStretch(1)

    def _update_view(self) -> None:
        super()._update_view()
        # Like the connection box, it can't change while work is running.
        self.remember_direct.setEnabled(not self.locked)

    def activated(self) -> None:
        # Only before details are read: never disturb a later stage.
        if (self._settings.youtube_remember_direct
                and self._session.state is State.IDLE):
            self.advanced.set_mode(ConnectionMode.DIRECT)
            self._set_notice(self.tr(
                "Direct is selected (remembered for YouTube). It may expose your "
                "own IP address."))

    def settings_reset(self) -> None:
        """Remembering Direct was reset too: go back to the safe connection."""
        was_on = self.remember_direct.isChecked()
        self.remember_direct.blockSignals(True)
        self.remember_direct.setChecked(False)
        self.remember_direct.blockSignals(False)
        if was_on and not self.locked:
            self.advanced.set_mode(ConnectionMode.SYSTEM_PROXY)
            self._set_notice("")

    def _on_remember_toggled(self, checked: bool) -> None:
        self._settings.youtube_remember_direct = checked
        if checked:
            # The warning stays next to the box while Direct is selected.
            self.advanced.set_mode(ConnectionMode.DIRECT)
        else:
            self._set_notice("")
