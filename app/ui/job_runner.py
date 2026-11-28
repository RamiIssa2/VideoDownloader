"""Run one blocking job in a background thread and report back through signals."""

import threading

from PySide6.QtCore import QObject, Signal


class JobRunner(QObject):
    # Signals emitted from the worker thread are delivered on the UI thread.
    progress = Signal(object)
    status = Signal(str)
    finished = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: threading.Thread | None = None

    def start(self, job) -> None:
        self._thread = threading.Thread(
            target=lambda: self.finished.emit(job()), daemon=True)
        self._thread.start()

    def wait(self, timeout: float) -> None:
        if self._thread is not None:
            self._thread.join(timeout)
