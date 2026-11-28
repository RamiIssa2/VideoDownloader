"""Progress bar with percentage, sizes, speed and time left."""

from PySide6.QtWidgets import QProgressBar, QVBoxLayout, QWidget

from app.core.formatting import format_progress
from app.core.models import Progress
from app.ui.widgets.common import plain_label

_STEPS = 1000


class ProgressPanel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.details = plain_label("muted")
        layout.addWidget(self.bar)
        layout.addWidget(self.details)
        self._last_value = 0
        self.reset()

    def reset(self) -> None:
        self._last_value = 0
        self.bar.setRange(0, _STEPS)
        self.bar.setValue(0)
        self.details.setText("")

    def set_busy(self) -> None:
        self.bar.setRange(0, 0)  # animated "working" bar

    def freeze(self) -> None:
        """Stop the animation and show the last known position."""
        self.bar.setRange(0, _STEPS)
        self.bar.setValue(self._last_value)

    def complete(self) -> None:
        self._last_value = _STEPS
        self.freeze()

    def show_progress(self, progress: Progress) -> None:
        if progress.percent is None:
            self.set_busy()
        else:
            self._last_value = int(progress.percent * _STEPS / 100)
            self.freeze()
        self.details.setText(format_progress(progress, "  ·  "))
