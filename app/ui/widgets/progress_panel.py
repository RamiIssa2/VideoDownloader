"""A moving bar shown while the app works on a link."""

from PySide6.QtWidgets import QProgressBar, QVBoxLayout, QWidget


class ProgressPanel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        layout.addWidget(self.bar)
        self.reset()

    def reset(self) -> None:
        self.bar.setRange(0, 1)
        self.bar.setValue(0)

    def set_busy(self) -> None:
        self.bar.setRange(0, 0)  # animated "working" bar
