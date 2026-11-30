"""Runs the Downloads list's work in the background and tells the window."""

from contextlib import contextmanager

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from app.core.manager import DownloadManager
from app.ui.job_runner import JobRunner


class DownloadsController(QObject):
    changed = Signal()       # redraw the list
    message = Signal(str)    # something the list can't show by itself

    def __init__(self, manager: DownloadManager) -> None:
        super().__init__()
        self.manager = manager
        self.runner = JobRunner(self)
        self.runner.progress.connect(self._on_progress)
        self.runner.status.connect(self._on_status)
        self.runner.finished.connect(self._on_finished)
        self.timer = QTimer(self)  # drives the automatic-retry countdown
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.timer.start()

    @contextmanager
    def question(self):
        """While a question is open, no automatic retry starts behind it."""
        self.manager.holds += 1
        try:
            yield
        finally:
            self.manager.holds -= 1

    def _run(self, job) -> bool:
        if job is None:
            return False
        self.runner.start(job)
        self.changed.emit()
        return True

    def _callbacks(self):
        return self.runner.progress.emit, self.runner.status.emit

    # ----- actions -----

    def add(self, session, folder, name, mode, max_quality, overwrite) -> bool:
        if not self.manager.can_add:
            return False
        self.message.emit("")
        return self._run(self.manager.add(
            session, folder, name, mode, max_quality, overwrite,
            *self._callbacks()))

    def resume(self, record_id: int) -> bool:
        self.message.emit("")
        return self._run(self.manager.resume(record_id, *self._callbacks()))

    def retry_now(self, record_id: int) -> bool:
        return self._run(self.manager.retry_now(record_id, *self._callbacks()))

    def start_again(self, record_id: int, overwrite=False, name=None) -> bool:
        self.message.emit("")
        started = self._run(self.manager.start_again(
            record_id, *self._callbacks(), overwrite=overwrite, name=name))
        if not started:
            self.message.emit(self.tr(
                "It couldn't start again. If a program is using the partial "
                "files, close it and try again."))
        return started

    def pause(self, record_id: int) -> None:
        self.manager.pause(record_id)
        self.changed.emit()

    def cancel(self, record_id: int) -> None:
        self._report(self.manager.cancel(record_id))
        self.changed.emit()

    def stop_retrying(self, record_id: int) -> None:
        if self.manager.retry_waiting(record_id):
            self.manager.stop_retry()
            self.changed.emit()

    # ----- from the background thread and the timer -----

    def tick(self) -> None:
        if self.manager.retry_id is None:
            return
        job = self.manager.tick(*self._callbacks())
        if not self._run(job):
            self.changed.emit()

    @Slot(object)
    def _on_progress(self, progress) -> None:
        self.manager.on_progress(progress)
        self.changed.emit()

    @Slot(str)
    def _on_status(self, message: str) -> None:
        self.manager.on_status(message)
        self.changed.emit()

    @Slot(object)
    def _on_finished(self, outcome) -> None:
        self._report(self.manager.finish(outcome))
        self.changed.emit()

    def _report(self, finished) -> None:
        if finished is not None and finished.cleanup_failed:
            self.message.emit(self.tr(
                "Cancelled, but some partial files couldn't be deleted. See the "
                ".incomplete folder in your download folder."))

    # ----- closing -----

    def is_downloading(self) -> bool:
        return self.manager.active_id is not None

    def shutdown(self) -> None:
        """Stop before the app closes. Partial files are kept."""
        self.timer.stop()
        self.manager.request_stop_for_close()
        self.manager.close(self.runner.wait(15))
