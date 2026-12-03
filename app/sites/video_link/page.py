"""The Video link page. Change its layout and options here."""

from PySide6.QtWidgets import QVBoxLayout

from app.ui.download_flow import DownloadFlowPage


class VideoLinkPage(DownloadFlowPage):
    link_placeholder = "Paste a video link"

    def build_layout(self, layout: QVBoxLayout) -> None:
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
