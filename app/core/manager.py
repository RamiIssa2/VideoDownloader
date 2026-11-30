"""Every download in the Downloads list. No UI code, threads or timers.

As with DownloadSession: methods that start work return a job to run in a
background thread. Pass its progress and messages to on_progress/on_status, and
its Outcome to finish(), all on the main thread. One download runs at a time.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from app.core.models import (
    ConnectionMode,
    DownloadMode,
    DownloadRecord,
    PendingDownload,
    Progress,
    RecordState,
)
from app.core.retry import AutoRetry
from app.core.session import DownloadSession, Job, Outcome, OutcomeKind, State
from app.engine.errors import ErrorKind
from app.engine.ytdlp import RETRYABLE, YtDlpEngine
from app.sites.registry import get_source

log = logging.getLogger(__name__)

SAVE_PROGRESS_SECONDS = 5  # so progress survives a crash, without constant writes
# These aren't fixed by trying the same download again.
NOT_RESUMABLE = (ErrorKind.FILE_EXISTS.name, ErrorKind.PLAYLIST.name)


class Activity(Enum):
    """What the running download is doing."""

    STARTING = "starting"
    DOWNLOADING = "downloading"
    SAVING = "saving"          # combining or converting after the download
    PAUSING = "pausing"
    CANCELLING = "cancelling"


@dataclass(frozen=True)
class Finished:
    """What happened when a job ended."""

    record: DownloadRecord
    removed: bool = False          # cancelled: it left the list
    cleanup_failed: bool = False


class _SessionStore:
    """Lets a session save its request into this record."""

    def __init__(self, manager: "DownloadManager", record: DownloadRecord) -> None:
        self._manager = manager
        self._record = record

    def save(self, pending: PendingDownload) -> None:
        # May run on the download thread, before any data arrives.
        self._record.request = pending.request
        self._manager._save(self._record)

    def clear(self) -> None:
        pass  # the manager decides what happens to the record


class DownloadManager:
    def __init__(
        self,
        engine: YtDlpEngine,
        history,
        settings,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._engine = engine
        self._history = history
        self._settings = settings
        self._clock = clock
        self._sessions: dict[int, DownloadSession] = {}  # unfinished only
        self._saved_at = 0.0
        self._temporary_id = 0
        self.records: list[DownloadRecord] = []          # newest first
        self.active_id: int | None = None
        self.activity: Activity | None = None
        self.speed: float | None = None
        self.eta: int | None = None
        self.retry = AutoRetry()
        self.retry_id: int | None = None
        self.holds = 0  # open questions: no automatic retry starts behind them

    # ----- the list -----

    def load(self, pending_store=None) -> None:
        """Read the saved list. Requests nothing from any website."""
        self.records = self._history.load()
        if pending_store is not None:
            self._import_pending(pending_store)
        for record in self.records:
            if record.is_unfinished:
                session = self._new_session(record)
                session.restore(PendingDownload(
                    record.source_id, record.title, record.request))
                record.request = session.request  # with the source's options

    def _import_pending(self, pending_store) -> None:
        """Carry over the unfinished download saved by the previous version."""
        pending = pending_store.load()
        if pending is None:
            return
        record = DownloadRecord(pending.source_id, pending.title, pending.request,
                                created=self._clock())
        if self._history.save(record):
            pending_store.clear()
            log.info("The earlier unfinished download was added to the list")
        else:
            self._give_temporary_id(record)  # keep pending.json for next time
        self.records.insert(0, record)

    def _new_session(self, record: DownloadRecord) -> DownloadSession:
        source = get_source(record.source_id)
        session = DownloadSession(
            self._engine, extra_args=source.ytdlp_args,
            store=_SessionStore(self, record), source_id=record.source_id,
            quick_server_retry=source.server_retry_delays is None)
        self._sessions[record.id] = session
        return session

    def get(self, record_id: int) -> DownloadRecord | None:
        return next((r for r in self.records if r.id == record_id), None)

    @property
    def can_add(self) -> bool:
        """For now, one unfinished download at a time. The queue comes later."""
        return not any(r.is_unfinished for r in self.records)

    @property
    def has_finished(self) -> bool:
        return any(not r.is_unfinished for r in self.records)

    @staticmethod
    def file_missing(record: DownloadRecord) -> bool:
        """Checked on this PC only."""
        return (not record.is_unfinished
                and (record.file_path is None or not record.file_path.is_file()))

    def _give_temporary_id(self, record: DownloadRecord) -> None:
        self._temporary_id -= 1
        record.id = self._temporary_id

    def _save(self, record: DownloadRecord) -> None:
        if not record.is_unfinished and not self._settings.keep_history:
            return
        if not self._history.save(record) and record.id is None:
            self._give_temporary_id(record)  # still works until the app closes

    # ----- starting and controlling downloads -----

    def add(
        self,
        session: DownloadSession,
        folder: Path,
        name: str | None,
        mode: DownloadMode,
        max_quality: int | None,
        overwrite: bool,
        on_progress: Callable[[Progress], None],
        on_status: Callable[[str], None],
    ) -> Job:
        """Take over a session whose details are read, and start downloading."""
        if not self.can_add:
            raise RuntimeError("Another download is unfinished")
        record = DownloadRecord(session.source_id, session.info.title, None,
                                created=self._clock())
        session.attach_store(_SessionStore(self, record))
        # This sets record.request and saves the record, which gives it an id.
        job = session.begin_download(folder, name, on_progress, on_status,
                                     overwrite=overwrite, mode=mode,
                                     max_quality=max_quality)
        self.records.insert(0, record)
        self._sessions[record.id] = session
        self.retry.reset()
        self.retry_id = None
        self._started(record)
        return job

    def _started(self, record: DownloadRecord) -> None:
        self.active_id = record.id
        self.activity = Activity.STARTING
        self.speed = self.eta = None
        record.state = RecordState.UNFINISHED
        record.error_kind, record.error_detail = None, ""
        self._save(record)

    def can_resume(self, record_id: int) -> bool:
        record = self.get(record_id)
        session = self._sessions.get(record_id)
        return (self.active_id is None and record is not None
                and session is not None and session.state is State.PAUSED
                and record.error_kind not in NOT_RESUMABLE)

    def resume(self, record_id: int, on_progress, on_status) -> Job | None:
        """The user asked to continue (also "Retry" after an error)."""
        if not self.can_resume(record_id):
            return None
        self.stop_retry()
        return self._resume(record_id, on_progress, on_status)

    def _resume(self, record_id: int, on_progress, on_status) -> Job:
        job = self._sessions[record_id].begin_resume(on_progress, on_status)
        self._started(self.get(record_id))
        return job

    def pause(self, record_id: int) -> None:
        if record_id == self.active_id and self.activity is not Activity.CANCELLING:
            self.activity = Activity.PAUSING
            self._sessions[record_id].request_stop()

    def cancel(self, record_id: int) -> Finished | None:
        """Give up on an unfinished download and delete its partial files.

        Returns None if it is still stopping; finish() then reports the result.
        """
        record = self.get(record_id)
        if record is None or not record.is_unfinished:
            return None
        session = self._sessions[record_id]
        if record_id == self.active_id:
            self.activity = Activity.CANCELLING
            session.cancel()
            return None
        if record_id == self.retry_id:
            self.stop_retry()
        if session.state is State.PAUSED:
            cleaned = session.cancel()
        else:
            cleaned = self._engine.discard_partial(record.request)
        self._remove(record)
        return Finished(record, removed=True, cleanup_failed=not cleaned)

    def start_again(
        self, record_id: int, on_progress, on_status,
        overwrite: bool = False, name: str | None = None,
    ) -> Job | None:
        """Download from the beginning. None if it can't (see the log)."""
        record = self.get(record_id)
        if self.active_id is not None or record is None or not record.is_unfinished:
            return None
        self.stop_retry()
        job = self._sessions[record_id].begin_again(
            on_progress, on_status, overwrite=overwrite, name=name)
        if job is None:
            return None
        record.downloaded = record.total = None
        record.total_is_estimate = False
        self._started(record)
        return job

    def can_change_connection(self, record_id: int) -> bool:
        session = self._sessions.get(record_id)
        return (record_id != self.active_id and session is not None
                and session.state is State.PAUSED)

    def set_connection(self, record_id: int, connection: ConnectionMode) -> bool:
        if not self.can_change_connection(record_id):
            return False
        if self.get(record_id).request.connection is not connection:
            if record_id == self.retry_id:
                self.stop_retry()  # never retry over a connection just changed
            self._sessions[record_id].set_connection(connection)
        return True

    # ----- while a download runs -----

    def on_progress(self, progress: Progress) -> None:
        record = self.get(self.active_id)
        if record is None or self.activity in (Activity.PAUSING,
                                               Activity.CANCELLING):
            return
        self.activity = Activity.DOWNLOADING
        self.speed, self.eta = progress.speed, progress.eta_seconds
        if progress.downloaded_bytes is not None:
            record.downloaded = progress.downloaded_bytes
            record.total = progress.total_bytes
            record.total_is_estimate = progress.total_is_estimate
        if self._clock() - self._saved_at >= SAVE_PROGRESS_SECONDS:
            self._saved_at = self._clock()
            self._save(record)

    def on_status(self, message: str) -> None:
        if self.active_id is None or self.activity in (Activity.PAUSING,
                                                       Activity.CANCELLING):
            return
        if message.startswith(("Combining", "Saving")):
            self.activity = Activity.SAVING
            self.speed = self.eta = None
        elif not message.startswith("Downloading"):
            self.activity = Activity.STARTING
            self.speed = self.eta = None

    def finish(self, outcome: Outcome, allow_retry: bool = True) -> Finished | None:
        record = self.get(self.active_id)
        if record is None:
            return None
        session = self._sessions[record.id]
        report = session.finish(outcome)
        self.active_id = self.activity = None
        self.speed = self.eta = None

        if outcome.kind is OutcomeKind.COMPLETED:
            if outcome.result.already_existed:
                self._fail(record, ErrorKind.FILE_EXISTS,
                           str(outcome.result.path or ""))
            else:
                self._complete(record, outcome.result.path)
            self.stop_retry()
        elif report.cancelled:
            self.stop_retry()
            self._remove(record)
            return Finished(record, removed=True,
                            cleanup_failed=report.cleanup_failed)
        elif outcome.kind is OutcomeKind.STOPPED:
            self.stop_retry()
            self._save(record)
        else:
            self._fail(record, outcome.error.kind, outcome.error.detail)
            if not (allow_retry and self._schedule_retry(record, outcome.error.kind)):
                self.retry.stop()
                self.retry_id = None
        return Finished(record)

    def _fail(self, record: DownloadRecord, kind: ErrorKind, detail: str) -> None:
        record.state = RecordState.ERROR
        record.error_kind, record.error_detail = kind.name, detail
        self._save(record)

    def _complete(self, record: DownloadRecord, path: Path | None) -> None:
        record.state = RecordState.COMPLETE
        record.file_path = path
        record.finished = self._clock()
        try:
            record.size = path.stat().st_size if path else None
        except OSError:
            record.size = record.total
        self._sessions.pop(record.id, None)
        if self._settings.keep_history:
            self._save(record)
        else:
            self._history.delete(record.id)  # shown until the app closes

    # ----- automatic retry -----

    def _schedule_retry(self, record: DownloadRecord, kind: ErrorKind) -> bool:
        if (not self._settings.auto_retry or kind not in RETRYABLE
                or not self.can_resume(record.id)):
            return False
        limited = (get_source(record.source_id).server_retry_delays
                   if kind is ErrorKind.SERVER_UNAVAILABLE else None)
        if not self.retry.schedule(limited):
            return False
        self.retry_id = record.id
        return True

    def retry_waiting(self, record_id: int) -> bool:
        return record_id == self.retry_id and self.retry.waiting

    def tick(self, on_progress, on_status) -> Job | None:
        """Call once a second. Returns a job when it's time to retry."""
        if self.holds or self.retry_id is None or not self.retry.waiting:
            return None
        if not self._settings.auto_retry:  # turned off during the countdown
            self.stop_retry()
            return None
        if not self.retry.tick():
            return None
        return self._resume(self.retry_id, on_progress, on_status)

    def retry_now(self, record_id: int, on_progress, on_status) -> Job | None:
        if not self.retry_waiting(record_id) or not self.can_resume(record_id):
            return None
        self.retry.stop()  # this retry still counts
        return self._resume(record_id, on_progress, on_status)

    def stop_retry(self) -> None:
        """Stop counting down. The next retries start a new series."""
        self.retry.reset()
        self.retry_id = None

    # ----- finished downloads -----

    def _remove(self, record: DownloadRecord) -> None:
        self._sessions.pop(record.id, None)
        if record in self.records:
            self.records.remove(record)
        self._history.delete(record.id)

    def remove(self, record_id: int) -> None:
        """Take a finished download off the list. Its file is kept."""
        record = self.get(record_id)
        if record is not None and not record.is_unfinished:
            self._remove(record)

    def delete_file(self, record_id: int, trash: Callable[[Path], None]) -> bool:
        """Move a finished file to the Recycle Bin and remove it from the list.

        trash must never delete permanently. False if the file is still there.
        """
        record = self.get(record_id)
        if record is None or record.is_unfinished:
            return False
        if not self.file_missing(record):
            try:
                trash(record.file_path)
            except OSError:
                log.exception("Could not move the file to the Recycle Bin")
            if record.file_path.exists():
                log.warning("The file wasn't moved to the Recycle Bin")
                return False
            log.info("File moved to the Recycle Bin")
        self._remove(record)
        return True

    def clear_history(self) -> None:
        """Remove every finished entry. Files are kept."""
        for record in [r for r in self.records if not r.is_unfinished]:
            self._remove(record)

    def set_keep_history(self, keep: bool, remove_existing: bool = False) -> None:
        self._settings.keep_history = keep
        if keep:  # save what was only being shown
            for record in self.records:
                if not record.is_unfinished:
                    self._save(record)
        elif remove_existing:
            self.clear_history()

    # ----- closing -----

    def request_stop_for_close(self) -> None:
        if self.active_id is not None:
            self._sessions[self.active_id].request_stop()

    def close(self, outcome: Outcome | None = None) -> None:
        """Call when the app closes, with the stopped job's outcome if it ended."""
        self.retry.stop()
        if self.active_id is None:
            return
        if outcome is not None:
            self.finish(outcome, allow_retry=False)
        else:  # it didn't stop in time: it will be shown as paused
            self._save(self.get(self.active_id))
