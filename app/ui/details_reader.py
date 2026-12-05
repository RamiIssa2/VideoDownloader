"""Reads single videos' details for the playlist list, one at a time, paced by
core.read_queue. The read runs in a background thread; results come back through
signals on the UI thread."""

import threading
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from app.core.models import ConnectionMode
from app.core.read_queue import ReadQueue
from app.engine.errors import EngineError, ErrorKind

WAIT_SECONDS = 5


class DetailsReader(QObject):
    # position, seconds until the read starts (waiting)
    waiting = Signal(int, int)
    # position: the read started
    started = Signal(int)
    # position, a VideoInfo or an EngineError
    result = Signal(int, object)
    # position: removed from the waiting list
    cancelled = Signal(int)

    def __init__(self, read: Callable, wait_enabled: Callable[[], bool]) -> None:
        super().__init__()
        self._read = read                    # read(url, connection) -> VideoInfo
        self._wait_enabled = wait_enabled
        self._queue = ReadQueue(time.monotonic)
        self._jobs: dict[int, tuple[str, ConnectionMode]] = {}
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)

    def _wait(self) -> int:
        return WAIT_SECONDS if self._wait_enabled() else 0

    def request(self, position: int, url: str, connection: ConnectionMode) -> None:
        self._jobs[position] = (url, connection)
        self._queue.add(position)
        self._tick()
        self._timer.start()

    def cancel(self, position: int) -> None:
        if self._queue.cancel(position):
            self._jobs.pop(position, None)
            self.cancelled.emit(position)

    def cancel_all(self) -> None:
        for position in self._queue.cancel_all():
            self._jobs.pop(position, None)
            self.cancelled.emit(position)

    def is_busy(self, position: int) -> bool:
        return self._queue.is_waiting(position) or self._queue.reading == position

    def _tick(self) -> None:
        position = self._queue.next_to_start(self._wait())
        if position is not None:
            url, connection = self._jobs.pop(position)
            self.started.emit(position)
            threading.Thread(target=self._work, args=(position, url, connection),
                             daemon=True).start()
        left = self._queue.seconds_left(self._wait())
        for waiting in list(self._jobs):
            if self._queue.is_waiting(waiting):
                self.waiting.emit(waiting, left)
        if self._queue.reading is None and not self._jobs:
            self._timer.stop()

    def _work(self, position: int, url: str, connection: ConnectionMode) -> None:
        try:
            outcome = self._read(url, connection)
        except EngineError as error:
            outcome = error
        except Exception:  # never leave a row stuck on "Reading"
            outcome = EngineError(ErrorKind.UNKNOWN)
        self.result.emit(position, outcome)

    def done(self, position: int) -> None:
        """The UI has the result of a read: the next one may be due."""
        self._queue.finish()
        self._tick()
        if self._jobs:
            self._timer.start()
