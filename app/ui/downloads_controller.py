"""Runs the Downloads list's work in the background and tells the window."""

import threading
from contextlib import contextmanager

from PySide6.QtCore import QObject, QTimer, Signal, Slot

from app.core.manager import MAX_PARALLEL, QUEUED, DownloadManager


class _Callbacks:
    """Progress and status of one download, sent from its thread to the
    controller with the download's id. The id is set once the manager has
    started the job (before it runs)."""

    def __init__(self, controller: "DownloadsController") -> None:
        self.record_id: int | None = None
        self._controller = controller

    def progress(self, progress) -> None:
        self._controller.progress_signal.emit(self.record_id, progress)

    def status(self, message: str) -> None:
        self._controller.status_signal.emit(self.record_id, message)


class DownloadsController(QObject):
    changed = Signal()       # redraw the list
    message = Signal(str)    # something the list can't show by itself
    # Emitted from the download threads; delivered on the UI thread.
    progress_signal = Signal(object, object)
    status_signal = Signal(object, str)
    finished_signal = Signal(object, object)

    def __init__(self, manager: DownloadManager) -> None:
        super().__init__()
        self.manager = manager
        self._threads: dict[int, threading.Thread] = {}
        self._outcomes: dict[int, object] = {}
        self.progress_signal.connect(self._on_progress)
        self.status_signal.connect(self._on_status)
        self.finished_signal.connect(self._on_finished)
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

    def _begin(self, call) -> bool:
        """Call a manager method that takes (…, on_progress, on_status). True
        if the download started or was queued."""
        callbacks = _Callbacks(self)
        job = call(callbacks.progress, callbacks.status)
        if job is None:
            return False
        if job is not QUEUED:
            callbacks.record_id = job.record_id
            self._launch(job)
        self.changed.emit()
        return True

    def _launch(self, job) -> None:
        record_id = job.record_id

        def work() -> None:
            outcome = job()
            self._outcomes[record_id] = outcome
            self.finished_signal.emit(record_id, outcome)

        thread = threading.Thread(target=work, daemon=True)
        self._threads[record_id] = thread
        thread.start()

    def start_next(self) -> None:
        """Start the waiting downloads that may start now (as many as there
        are free places)."""
        for _ in range(MAX_PARALLEL):
            if not self._begin(self.manager.next_job):
                break

    # ----- actions -----

    def add(self, session, folder, name, mode, max_quality, overwrite) -> bool:
        self.message.emit("")
        return self._begin(lambda p, st: self.manager.add(
            session, folder, name, mode, max_quality, overwrite, p, st))

    def add_playlist(self, items) -> None:
        """Queue the chosen videos of a playlist. Nothing is requested now; the
        first one starts when it may, the rest follow with the usual wait."""
        added, skipped = self.manager.add_playlist(items)
        self.start_next()
        self.changed.emit()
        text = self.tr("Added {} videos to the queue.").format(added)
        if skipped:
            text += " " + self.tr("{} were already waiting and were skipped.").format(skipped)
        self.message.emit(text)

    def resume(self, record_id: int) -> bool:
        self.message.emit("")
        return self._begin(lambda p, st: self.manager.resume(record_id, p, st))

    def start_now(self, record_id: int) -> bool:
        self.message.emit("")
        return self._begin(lambda p, st: self.manager.start_now(record_id, p, st))

    def retry_now(self, record_id: int) -> bool:
        return self._begin(lambda p, st: self.manager.retry_now(record_id, p, st))

    def start_again(self, record_id: int, overwrite=False, name=None) -> bool:
        self.message.emit("")
        started = self._begin(lambda p, st: self.manager.start_again(
            record_id, p, st, overwrite=overwrite, name=name))
        if not started:
            self.message.emit(self.tr(
                "It couldn't start again. If a program is using the partial "
                "files, close it and try again."))
        return started

    def pause(self, record_id: int) -> None:
        self.manager.pause(record_id)
        self.changed.emit()

    def pause_queue(self) -> None:
        self.manager.pause_queue()
        self.changed.emit()

    def resume_queue(self) -> None:
        self.manager.resume_queue()
        self.start_next()
        self.changed.emit()

    def cancel(self, record_id: int) -> None:
        self._report(self.manager.cancel(record_id))
        self.changed.emit()

    def cancel_many(self, record_ids: list[int]) -> None:
        """Cancel several downloads (a playlist's remaining ones), in the order
        given."""
        for record_id in record_ids:
            self._report(self.manager.cancel(record_id))
        self.changed.emit()

    def stop_retrying(self, record_id: int) -> None:
        if self.manager.retry_waiting(record_id):
            self.manager.stop_retry()
            self.changed.emit()

    # ----- from the background thread and the timer -----

    def tick(self) -> None:
        manager = self.manager
        started = (manager.retry_id is not None
                   and self._begin(manager.tick))
        if not started:
            self.start_next()
            if manager.retry_id is not None or manager.queue:
                self.changed.emit()  # countdowns and the waiting gap

    @Slot(object, object)
    def _on_progress(self, record_id, progress) -> None:
        self.manager.on_progress(progress, record_id)
        self.changed.emit()

    @Slot(object, str)
    def _on_status(self, record_id, message: str) -> None:
        self.manager.on_status(message, record_id)
        self.changed.emit()

    @Slot(object, object)
    def _on_finished(self, record_id, outcome) -> None:
        self._threads.pop(record_id, None)
        self._outcomes.pop(record_id, None)
        self._report(self.manager.finish(outcome, record_id=record_id))
        self.start_next()
        self.changed.emit()

    def _report(self, finished) -> None:
        if finished is not None and finished.renamed:
            self.message.emit(self.tr(
                "A file with that name appeared, so the download was renamed "
                "“{}”.").format(finished.record.request.name))
        if finished is not None and finished.cleanup_failed:
            self.message.emit(self.tr(
                "Cancelled, but some partial files couldn't be deleted. See the "
                ".incomplete folder in your download folder."))

    # ----- closing -----

    def is_downloading(self) -> bool:
        return bool(self.manager.running)

    def shutdown(self) -> None:
        """Stop before the app closes. Partial files are kept."""
        self.timer.stop()
        self.manager.request_stop_for_close()
        outcomes = {}
        for record_id, thread in list(self._threads.items()):
            thread.join(15)
            outcomes[record_id] = self._outcomes.get(record_id)
        self.manager.close(outcomes)
