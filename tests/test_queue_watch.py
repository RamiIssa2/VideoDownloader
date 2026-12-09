from types import SimpleNamespace

from app.core.models import RecordState
from app.core.queue_watch import QueueResult, QueueWatcher


def rec(i, state):
    return SimpleNamespace(id=i, state=state)


def world(records, active=None, queue=(), retry=None):
    return SimpleNamespace(records=records, active_id=active, queue=list(queue),
                           retry_id=retry)


def test_reports_once_when_the_queue_finishes():
    w = QueueWatcher()
    assert w.update(world([rec(1, RecordState.UNFINISHED)], active=1, queue=[2])) is None
    assert w.update(world([rec(1, RecordState.COMPLETE), rec(2, RecordState.UNFINISHED)],
                          active=2)) is None
    done = world([rec(1, RecordState.COMPLETE), rec(2, RecordState.ERROR)])
    assert w.update(done) == QueueResult(1, 1)
    assert w.update(done) is None


def test_nothing_ran_nothing_reported():
    assert QueueWatcher().update(world([rec(1, RecordState.COMPLETE)])) is None


def test_a_paused_download_is_not_finished():
    w = QueueWatcher()
    w.update(world([rec(1, RecordState.UNFINISHED), rec(2, RecordState.UNFINISHED)],
                   active=1, queue=[2]))
    paused = world([rec(1, RecordState.COMPLETE), rec(2, RecordState.UNFINISHED)])
    assert w.update(paused) is None


def test_a_coming_retry_is_not_finished():
    w = QueueWatcher()
    w.update(world([rec(1, RecordState.UNFINISHED)], active=1))
    assert w.update(world([rec(1, RecordState.ERROR)], retry=1)) is None
    assert w.update(world([rec(1, RecordState.COMPLETE)])) == QueueResult(1, 0)
