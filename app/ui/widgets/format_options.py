"""Download type, quality and estimated size."""

from PySide6.QtWidgets import QFormLayout, QWidget

from app.core.formatting import format_size
from app.core.models import DownloadMode, VideoInfo
from app.core.output import LABELS, default_for, formats_for, note, resolve, valid_for
from app.core.selection import (
    available_modes,
    default_quality,
    estimate_size,
    has_audio_only_stream,
    qualities,
)
from app.ui.widgets.choice import Choice
from app.ui.widgets.common import plain_label
from app.ui.widgets.short_warning import ShortWarning


class FormatOptions(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._info: VideoInfo | None = None
        self._defaults = ("mp3", "original")   # audio, video
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(14)
        self.type = Choice()
        form.addRow(self.tr("Download type"), self.type)
        # The label is kept so that the whole quality row can be hidden.
        self.quality_label = plain_label()
        self.quality_label.setText(self.tr("Quality"))
        self.quality = Choice()
        form.addRow(self.quality_label, self.quality)
        self.format = Choice()
        form.addRow(self.tr("Format"), self.format)
        self.format_note = plain_label("muted")
        self.format_note.setWordWrap(True)
        form.addRow(self.format_note)
        self.size = plain_label("muted")
        form.addRow(self.size)
        # Only when the site has no audio-only file (e.g. Wikimedia).
        self.audio_note = ShortWarning("", "")
        self.audio_note.setVisible(False)
        form.addRow(self.audio_note)
        self.type.currentIndexChanged.connect(self._on_type_changed)
        self.quality.currentIndexChanged.connect(self._update_size)
        self.format.currentIndexChanged.connect(self._on_format_changed)

    def set_defaults(self, audio: str, video: str) -> None:
        """The formats the settings start with, used at the next load."""
        self._defaults = (audio, video)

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

    def output(self) -> str:
        """The chosen format, e.g. "mp4" or "original"."""
        return self.format.currentData() or "original"

    def max_quality(self) -> int | None:
        """The chosen quality, or None when there is nothing to choose."""
        return self.quality.currentData()

    def set_choosable(self, enabled: bool) -> None:
        self.type.setEnabled(enabled)
        self.quality.setEnabled(enabled)
        self.format.setEnabled(enabled)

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
        self._fill_formats()
        self._info = info
        self._update_size()
        self._update_audio_note()

    def _fill_formats(self) -> None:
        """The formats that suit the type; the one chosen before is kept if it
        still suits, else the default for the type."""
        mode = self.mode()
        previous = self.format.currentData()
        audio, video = self._defaults
        kept = (valid_for(mode, previous) if previous in formats_for(mode)
                else default_for(mode, audio) if mode is DownloadMode.AUDIO_ONLY
                else valid_for(mode, video))
        self.format.blockSignals(True)
        self.format.clear()
        for kind in formats_for(mode):
            self.format.addItem(LABELS[kind], kind)
        self.format.setCurrentIndex(self.format.findData(kept))
        self.format.blockSignals(False)
        self.format_note.setText(note(mode, kept))
        self.format_note.setVisible(bool(self.format_note.text()))

    def _on_format_changed(self) -> None:
        if self._info is None:
            return
        self.format_note.setText(note(self.mode(), self.output()))
        self.format_note.setVisible(bool(self.format_note.text()))
        self._update_size()
        self._update_audio_note()

    def _update_size(self) -> None:
        if self._info is None:
            return
        size = estimate_size(self._info, self.mode(), self.max_quality(),
                             self.output())
        self.size.setText(
            self.tr("Estimated download size: unknown") if size is None
            else self.tr("Estimated download size: ~{}").format(format_size(size)))

    def _update_audio_note(self) -> None:
        info = self._info
        show = (info is not None and self.mode() is DownloadMode.AUDIO_ONLY
                and not has_audio_only_stream(info))
        if show:
            kind = LABELS[resolve(self.mode(), self.output(), info)]
            self.audio_note.set_text(
                self.tr("This site has no audio-only file. The audio is taken "
                        "from its smallest video and saved as {}.").format(kind),
                self.tr("The whole video file is downloaded, then the sound is "
                        "taken out of it with ffmpeg and saved as a {} file. "
                        "The size shown is the video file that is downloaded; "
                        "the audio file is much smaller.").format(kind))
        self.audio_note.setVisible(show)
