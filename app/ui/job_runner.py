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
        self._outcome = None

    def start(self, job) -> None:
        self._outcome = None

        def work() -> None:
            self._outcome = job()
            self.finished.emit(self._outcome)

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()

    def wait(self, timeout: float):
        """Wait for the job. Returns its outcome, or None if it hasn't ended.
        (While the app is closing, the finished signal may never arrive.)"""
        if self._thread is not None:
            self._thread.join(timeout)
        return self._outcome
