"""The question before the PC is shut down: a 60 second countdown with Cancel."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

SECONDS = 60


class ShutdownDialog(QDialog):
    """exec() is Accepted when the time is up, Rejected when cancelled."""

    def __init__(self, parent, seconds: int = SECONDS) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Shutting down"))
        self.setModal(True)
        self._left = seconds
        column = QVBoxLayout(self)
        column.setContentsMargins(20, 18, 20, 16)
        column.setSpacing(14)
        self.label = QLabel()
        column.addWidget(self.label)
        row = QHBoxLayout()
        row.addStretch(1)
        self.cancel = QPushButton(self.tr("Cancel shutdown"))
        self.cancel.setObjectName("primary")
        self.cancel.clicked.connect(lambda _c=False: self.reject())
        row.addWidget(self.cancel)
        column.addLayout(row)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._show_time()
        self._timer.start()

    def _show_time(self) -> None:
        self.label.setText(self.tr(
            "All downloads are done. The PC shuts down in {} seconds.").format(self._left))

    def _tick(self) -> None:
        self._left -= 1
        if self._left <= 0:
            self._timer.stop()
            self.accept()
            return
        self._show_time()
