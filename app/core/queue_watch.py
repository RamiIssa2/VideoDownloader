"""Notices that the queue has finished: nothing is running, nothing is waiting
and no retry is coming. Used for the notification and for "When all downloads
finish"."""

from dataclasses import dataclass

from app.core.models import RecordState


@dataclass(frozen=True)
class QueueResult:
    finished: int
    failed: int
    finished_titles: tuple[str, ...] = ()
    failed_titles: tuple[str, ...] = ()


class QueueWatcher:
    def __init__(self) -> None:
        self._working = False
        self._ids: set[int] = set()       # the downloads of this run

    def update(self, manager) -> QueueResult | None:
        """Call after every change. Returns the result once, when the queue
        has just finished (and something ran); otherwise None."""
        working = (manager.active_id is not None or bool(manager.queue)
                   or manager.retry_id is not None)
        if working:
            self._working = True
            if manager.active_id is not None:
                self._ids.add(manager.active_id)
            self._ids.update(manager.queue)
            return None
        if not self._working:
            return None
        self._working = False
        ids, self._ids = self._ids, set()
        records = [r for r in manager.records if r.id in ids]
        # A download the person paused is not finished: wait for it.
        if any(r.state is RecordState.UNFINISHED for r in manager.records):
            return None
        done = [r.title for r in records if r.state is RecordState.COMPLETE]
        bad = [r.title for r in records if r.state is RecordState.ERROR]
        if not done and not bad:
            return None
        return QueueResult(len(done), len(bad), tuple(done), tuple(bad))
