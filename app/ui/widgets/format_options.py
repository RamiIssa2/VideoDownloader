"""Download type, quality and estimated size."""

from PySide6.QtWidgets import QComboBox, QFormLayout, QWidget

from app.core.formatting import format_size
from app.core.models import DownloadMode, VideoInfo
from app.core.selection import (
    available_modes,
    default_quality,
    estimate_size,
    qualities,
)
from app.ui.widgets.common import plain_label


class FormatOptions(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._info: VideoInfo | None = None
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(14)
        self.type = QComboBox()
        form.addRow(self.tr("Download type"), self.type)
        # The label is kept so that the whole quality row can be hidden.
        self.quality_label = plain_label()
        self.quality_label.setText(self.tr("Quality"))
        self.quality = QComboBox()
        form.addRow(self.quality_label, self.quality)
        self.size = plain_label("muted")
        form.addRow(self.size)
        self.type.currentIndexChanged.connect(self._on_type_changed)
        self.quality.currentIndexChanged.connect(self._update_size)

    def load(self, info: VideoInfo) -> None:
        """Fill the choices for a newly read video, with the default selected."""
        self._info = None  # no updates while the boxes are being filled
        names = {
            DownloadMode.VIDEO_AUDIO: self.tr("Video with audio"),
            DownloadMode.AUDIO_ONLY: self.tr("Audio only"),
            DownloadMode.VIDEO_ONLY: self.tr("Video without audio"),
        }
        self.type.clear()
        for mode in available_modes(info):
            self.type.addItem(names[mode], mode.name)
        self.type.setCurrentIndex(0)
        self.quality.clear()
        self._info = info
        self._on_type_changed()

    def mode(self) -> DownloadMode:
        name = self.type.currentData()
        return DownloadMode[name] if name else DownloadMode.VIDEO_AUDIO

    def max_quality(self) -> int | None:
        """The chosen quality, or None when there is nothing to choose."""
        return self.quality.currentData()

    def set_choosable(self, enabled: bool) -> None:
        self.type.setEnabled(enabled)
        self.quality.setEnabled(enabled)

    def _on_type_changed(self) -> None:
        if self._info is None:
            return
        info, self._info = self._info, None
        previous = self.quality.currentData()
        choices = qualities(info, self.mode())
        self.quality.clear()
        for value in choices:
            self.quality.addItem(f"{value}p", value)
        if choices:
            keep = previous if previous in choices else default_quality(choices)
            self.quality.setCurrentIndex(choices.index(keep))
        self.quality.setVisible(bool(choices))
        self.quality_label.setVisible(bool(choices))
        self._info = info
        self._update_size()

    def _update_size(self) -> None:
        if self._info is None:
            return
        size = estimate_size(self._info, self.mode(), self.max_quality())
        self.size.setText(
            self.tr("Estimated download size: unknown") if size is None
            else self.tr("Estimated download size: ~{}").format(format_size(size)))
