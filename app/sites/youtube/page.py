"""The YouTube page. Change its layout and options here."""

from PySide6.QtWidgets import QVBoxLayout

from app.core.models import ConnectionMode
from app.core.session import State
from app.ui.download_flow import DownloadFlowPage


class YouTubePage(DownloadFlowPage):
    link_placeholder = "Paste a YouTube link"

    def build_layout(self, layout: QVBoxLayout) -> None:
        self._direct_from_settings = False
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

    def activated(self) -> None:
        super().activated()
        # The "Direct by default" setting lives in Settings. Only before details
        # are read: never disturb a later stage.
        if self._session.state is not State.IDLE:
            return
        if self._settings.youtube_remember_direct:
            self.advanced.set_mode(ConnectionMode.DIRECT)
            self._direct_from_settings = True
            self._set_notice(self.tr(
                "Direct is selected (the default for YouTube in Settings). It "
                "may expose your own IP address."))
        elif self._direct_from_settings:
            # The setting was turned off: take back what it had selected.
            self._direct_from_settings = False
            self.advanced.set_mode(ConnectionMode.SYSTEM_PROXY)
            self._set_notice("")
