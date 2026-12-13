"""Every download in the Downloads list. No UI code, threads or timers.

As with DownloadSession: methods that start work return a job to run in a
background thread. Pass its progress and messages to on_progress/on_status, and
its Outcome to finish(), all on the main thread. Up to `parallel_downloads` (a
setting, 1 by default) run at the same time; the others wait in the queue.
Methods that may only queue the download return QUEUED instead of a job. Call
next_job() now and then (the UI does it every second): it returns the job of
the next waiting download when it may start.

A job returned by the manager carries `record_id`, so the UI can tell which
download its progress and its Outcome belong to.
"""

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from app.core.output import extension, same_format
from app.core.naming import name_in_use, numbered_name, without_number
from app.core.models import (
    ConnectionMode,
    DownloadMode,
    DownloadRecord,
    DownloadRequest,
    PendingDownload,
    PlaylistItem,
    Progress,
    RecordState,
)
from app.core.retry import AutoRetry
from app.core.session import DownloadSession, Job, Outcome, OutcomeKind, State
from app.engine.errors import ErrorKind
from app.engine.ytdlp import RETRYABLE, YtDlpEngine
from app.sites.info import site_key, website
from app.sites.registry import get_source

log = logging.getLogger(__name__)

SAVE_PROGRESS_SECONDS = 5  # so progress survives a crash, without constant writes
# These aren't fixed by trying the same download again.
NOT_RESUMABLE = (ErrorKind.FILE_EXISTS.name, ErrorKind.PLAYLIST.name)

QUEUED = object()   # returned when a download was put in the queue, not started
GAP_SECONDS = 10    # between downloads from the same website
CAUTIOUS_WAIT_SECONDS = 3600
# Errors that hold the whole queue, and errors that hold one website's items.
_QUEUE_ERRORS = frozenset(kind.name for kind in (
    ErrorKind.NETWORK, ErrorKind.TIMEOUT, ErrorKind.SERVER_UNAVAILABLE,
    ErrorKind.TOOL_MISSING, ErrorKind.TOOL_PROBLEM, ErrorKind.FILE_PROBLEM))
_SITE_ERRORS = frozenset(kind.name for kind in (
    ErrorKind.RATE_LIMITED, ErrorKind.SIGN_IN_REQUIRED))
WHOLE_QUEUE = "*"


class Activity(Enum):
    """What the running download is doing."""

    STARTING = "starting"
    DOWNLOADING = "downloading"
    SAVING = "saving"          # combining or converting after the download
    PAUSING = "pausing"
    CANCELLING = "cancelling"


@dataclass
class RunState:
    """What one running download is doing."""

    activity: Activity = Activity.STARTING
    speed: float | None = None
    eta: int | None = None


class TaggedJob:
    """A job that knows which download it belongs to. Calling it runs the job."""

    def __init__(self, job: Job, record_id: int) -> None:
        self._job = job
        self.record_id = record_id

    def __call__(self) -> Outcome:
        return self._job()


MAX_PARALLEL = 3


@dataclass(frozen=True)
class Hold:
    """Waiting downloads that can't start until something is sorted out."""

    scope: str                 # WHOLE_QUEUE, or a website key
    site: str                  # website name, for messages
    kind: ErrorKind
    record_id: int             # the download to retry
    since: float | None        # when it failed; None: in an earlier session

    def needs_confirmation(self, now: float) -> bool:
        """Retrying too soon after "too many requests" is asked about first."""
        return (self.kind is ErrorKind.RATE_LIMITED
                and (self.since is None or now - self.since < CAUTIOUS_WAIT_SECONDS))


@dataclass(frozen=True)
class Finished:
    """What happened when a job ended."""

    record: DownloadRecord
    removed: bool = False          # cancelled: it left the list
    renamed: bool = False          # a file with its name appeared: "name (1)"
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
        self.seen_playlists = None   # set by the app: remembers playlists read
        self._sessions: dict[int, DownloadSession] = {}  # unfinished only
        self._saved_at = 0.0
        self._temporary_id = 0
        self.records: list[DownloadRecord] = []          # newest first
        self.running: dict[int, RunState] = {}           # in the order they started
        self.retry = AutoRetry()
        self.retry_id: int | None = None
        self.holds = 0  # open questions: nothing starts behind them
        self.queue: list[int] = []        # waiting downloads, next first
        self.queue_paused = False
        self._priority: set[int] = set()  # resumed by the user while busy
        self._no_gap: set[int] = set()    # renamed: no need to wait
        self._pausing_for_queue: set[int] = set()
        self._last_end: dict[str, float] = {}
        self._failed_at: dict[int, float] = {}
        self._unknown_failures: dict[str, list[int]] = {}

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
        waiting = sorted((r for r in self.records
                          if r.is_unfinished and r.queue_pos > 0),
                         key=lambda r: r.queue_pos)
        self.queue = [r.id for r in waiting]
        # After reopening, nothing starts until the user says so.
        self.queue_paused = bool(self.queue)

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

    # ----- the queue -----

    def _site(self, record: DownloadRecord) -> str:
        return site_key(record.request.url)

    def _sync_queue(self) -> None:
        """Save the queue order in the records."""
        for index, record_id in enumerate(self.queue):
            record = self.get(record_id)
            if record is not None and record.queue_pos != index + 1:
                record.queue_pos = index + 1
                self._save(record)
        for record in self.records:
            if record.queue_pos and record.id not in self.queue:
                record.queue_pos = 0
                if record.is_unfinished:
                    self._save(record)

    def _enqueue(self, record: DownloadRecord, priority: bool = False,
                 front: bool = False) -> None:
        """Back of the queue; priority goes after earlier priority items but
        before the rest; front goes first of all."""
        if record.id in self.queue:
            return
        if front:
            index = 0
        elif priority:
            index = sum(1 for i in self.queue if i in self._priority)
        else:
            index = len(self.queue)
        if priority or front:
            self._priority.add(record.id)
        self.queue.insert(index, record.id)
        self._sync_queue()

    def _unqueue(self, record_id: int) -> None:
        if record_id in self.queue:
            self.queue.remove(record_id)
        self._priority.discard(record_id)
        self._no_gap.discard(record_id)
        self._sync_queue()

    def is_waiting(self, record_id: int) -> bool:
        return record_id in self.queue

    # ----- what is running -----

    @property
    def max_parallel(self) -> int:
        """How many downloads may run at the same time (the setting, 1 to 3)."""
        value = getattr(self._settings, "parallel_downloads", 1)
        return min(MAX_PARALLEL, max(1, value if isinstance(value, int) else 1))

    def has_slot(self) -> bool:
        return len(self.running) < self.max_parallel

    @property
    def active_id(self) -> int | None:
        """The oldest running download (the only one when one runs at a time)."""
        return next(iter(self.running), None)

    @property
    def running_ids(self) -> list[int]:
        return list(self.running)

    def is_running(self, record_id: int) -> bool:
        return record_id in self.running

    @property
    def total_speed(self) -> float | None:
        """Bytes per second of everything that is downloading now, or None."""
        speeds = [r.speed for r in self.running.values() if r.speed]
        return sum(speeds) if speeds else None

    def _which(self, record_id: int | None) -> int | None:
        """The running download an event belongs to. Without an id, the only
        running one (a UI that runs several always says which)."""
        if record_id is not None:
            return record_id if record_id in self.running else None
        if len(self.running) == 1:
            return next(iter(self.running))
        if self.running:
            raise ValueError("Several downloads run: say which one.")
        return None

    def gap_left(self, record: DownloadRecord) -> int:
        """Seconds before this download's website may be asked again."""
        if record.id in self._no_gap:
            return 0
        last = self._last_end.get(self._site(record))
        if last is None:
            return 0
        return max(0, math.ceil(self.gap_seconds - (self._clock() - last)))

    @property
    def folded_groups(self) -> set[int]:
        return set(getattr(self._settings, "folded_groups", ()))

    def save_folded_groups(self, keys: set[int]) -> None:
        if hasattr(self._settings, "folded_groups"):
            self._settings.folded_groups = keys

    @property
    def gap_seconds(self) -> int:
        return getattr(self._settings, "gap_seconds", GAP_SECONDS)

    def active_holds(self) -> list[Hold]:
        """Why waiting downloads can't start. Worked out from the error rows, so
        it is the same after reopening."""
        found: dict[str, Hold] = {}
        for record in reversed(self.records):  # oldest first
            if (not record.is_unfinished or record.state is not RecordState.ERROR
                    or record.id in self.running
                    or record.error_kind is None):
                continue
            kind = ErrorKind[record.error_kind]
            if record.error_kind in _QUEUE_ERRORS:
                scope = WHOLE_QUEUE
            elif record.error_kind in _SITE_ERRORS:
                scope = self._site(record)
            else:
                continue
            found.setdefault(scope, Hold(
                scope, website(record.request.url)[1], kind, record.id,
                self._failed_at.get(record.id)))
        for scope, ids in self._unknown_failures.items():
            failed = [self.get(i) for i in ids]
            failed = [r for r in failed if r is not None
                      and r.state is RecordState.ERROR and r.id not in self.running]
            if len(failed) >= 2 and scope not in found:
                last = failed[-1]
                found[scope] = Hold(scope, website(last.request.url)[1],
                                    ErrorKind.UNKNOWN, last.id,
                                    self._failed_at.get(last.id))
        return list(found.values())

    def hold_for(self, record: DownloadRecord) -> Hold | None:
        holds = {h.scope: h for h in self.active_holds()}
        return holds.get(WHOLE_QUEUE) or holds.get(self._site(record))

    def waiting_on(self, hold: Hold) -> int:
        """How many waiting downloads this hold keeps from starting."""
        return sum(1 for i in self.queue
                   if (r := self.get(i)) is not None
                   and (hold.scope == WHOLE_QUEUE or self._site(r) == hold.scope))

    def next_job(self, on_progress, on_status) -> Job | None:
        """The next waiting download, if it may start now."""
        if self.holds or not self.has_slot() or self.queue_paused:
            return None
        holds = {h.scope: h for h in self.active_holds()}
        if WHOLE_QUEUE in holds:
            return None
        for record_id in self.queue:
            record = self.get(record_id)
            if (record is None or self._site(record) in holds
                    or self.gap_left(record) > 0):
                continue
            self._unqueue(record_id)
            self.stop_retry()
            return self._resume(record_id, on_progress, on_status)
        return None

    def set_speed_limit(self, kb: int) -> None:
        """For the downloads that start from now on (KB/s, 0: no limit)."""
        self._engine.rate_limit_kb = kb

    def pause_queue(self) -> None:
        """Pause the running download and start nothing else. The paused
        download goes back to the front of the queue."""
        self.queue_paused = True
        for record_id in list(self.running):
            if self.running[record_id].activity is not Activity.CANCELLING:
                self._pausing_for_queue.add(record_id)
                self.pause(record_id)

    def resume_queue(self) -> None:
        self.queue_paused = False
        log.info("Queue resumed: %d waiting, %d running, %d places",
                 len(self.queue), len(self.running), self.max_parallel)

    @property
    def queue_active(self) -> bool:
        """Is there anything for the Pause queue / Resume queue button to do?"""
        return bool(self.queue) or bool(self.running)

    # ----- before adding -----

    @staticmethod
    def _same_folder(a: Path, b: Path) -> bool:
        return str(a.expanduser().resolve()).casefold() == str(
            b.expanduser().resolve()).casefold()

    def find_duplicate(self, url: str, mode: DownloadMode,
                       max_quality: int | None, folder: Path,
                       output: str | None = None) -> DownloadRecord | None:
        """An unfinished download of the same link, type and quality in this
        folder. (Two of them would share partial files.)"""
        if mode is DownloadMode.AUDIO_ONLY:
            max_quality = None
        for record in self.records:
            request = record.request
            quality = (None if request.mode is DownloadMode.AUDIO_ONLY
                       else request.max_quality)
            if (record.is_unfinished and request.url.strip() == url.strip()
                    and request.mode is mode and quality == max_quality
                    and (output is None or same_format(request.output, output))
                    and self._same_folder(request.folder, folder)):
                return record
        return None

    def name_taken(self, folder: Path, name: str, exclude_id: int | None = None) -> bool:
        """Does another unfinished download in this folder use this file name?"""
        wanted = name.casefold()
        return any(
            r.is_unfinished and r.id != exclude_id and r.request.name
            and r.request.name.casefold() == wanted
            and self._same_folder(r.request.folder, folder)
            for r in self.records)

    def free_name(self, folder: Path, base: str, exclude_id: int | None = None) -> str:
        """"base (1)", or the first number that no file or waiting download uses."""
        return numbered_name(base, lambda name: name_in_use(folder, name)
                             or self.name_taken(folder, name, exclude_id))

    def add_playlist(self, items: list[PlaylistItem]) -> tuple[int, int]:
        """Add the videos of a playlist to the queue, in order. Nothing is
        requested from any website. A video that is already waiting or running
        (same link, type and folder) is skipped. Returns (added, skipped)."""
        created = []
        # Saved last video first, so that the first one is the newest entry:
        # the list shows newest first, also after reopening.
        for item in reversed(items):
            if self.find_duplicate(item.url, item.mode, item.max_quality,
                                   item.folder, item.output) is not None or any(
                    r.request.url == item.url and r.request.mode is item.mode
                    and same_format(r.request.output, item.output)
                    and self._same_folder(r.request.folder, item.folder)
                    for r in created):
                continue
            request = DownloadRequest(
                item.url, item.folder, item.name, connection=item.connection,
                mode=item.mode, max_quality=item.max_quality,
                output=item.output, overwrite=item.overwrite)
            record = DownloadRecord(
                item.source_id, item.title, request, created=self._clock(),
                playlist_id=item.playlist_id, playlist_title=item.playlist_title,
                playlist_pos=item.position, playlist_total=item.total)
            self._save(record)  # gives it an id
            session = self._new_session(record)
            session.restore(PendingDownload(record.source_id, record.title, request))
            record.request = session.request  # with the source's options
            if item.info is not None:
                session.set_prefetched(
                    item.info, self._clock() - item.info_read_at)
            created.append(record)
        created.reverse()
        self.records[0:0] = created   # the first video on top
        for record in created:
            self._enqueue(record)
        return len(created), len(items) - len(created)

    def video_status(self, url: str, folder: Path,
                     output: str | None = None) -> str | None:
        """What the list knows about a video link, for this folder: "list" if it
        is waiting or running here; "done" if it finished here and its file is
        still there; "elsewhere" if it finished only in another folder; None
        if nothing is known (including a finished file that was deleted).
        With a format given, a download in another format is a different file
        and counts for nothing (Original matches every format)."""
        found = None
        for record in self.records:
            if record.request.url.strip() != url.strip():
                continue
            here = self._same_folder(record.request.folder, folder)
            if record.is_unfinished:
                if here and (output is None
                             or same_format(record.request.output, output)):
                    return "list"
                continue
            if record.file_path is None or not Path(record.file_path).exists():
                continue                       # the file is gone: it counts for nothing
            # A finished file has its real extension: another format is another
            # file. Original matches any.
            wanted = extension(output)
            if (wanted is not None
                    and Path(record.file_path).suffix.lstrip(".").casefold()
                    != wanted.casefold()):
                continue
            if here:
                found = "done"
            else:
                found = found or "elsewhere"
        return found

    def note_playlist(self, info) -> set[str] | None:
        """A playlist was just read. Returns the video ids it had when it was
        last read (None the first time), and remembers the current ones."""
        if self.seen_playlists is None:
            return None
        return self.seen_playlists.update(
            info.playlist_id, [e.video_id for e in info.entries if e.video_id])

    @property
    def can_add(self) -> bool:
        return True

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
    ) -> "Job | object":
        """Take over a session whose details are read. It starts now if nothing
        else is running or waiting and its website is free; otherwise it waits
        in the queue (QUEUED)."""
        record = DownloadRecord(session.source_id, session.info.title, None,
                                created=self._clock())
        session.attach_store(_SessionStore(self, record))
        free = (self.has_slot() and not self.queue
                and not self.queue_paused and not self.holds)
        if free:
            probe = DownloadRecord(record.source_id, record.title,
                                   DownloadRequest(session.link, folder))
            free = (self.hold_for(probe) is None and self.gap_left(probe) == 0)
        if not free:
            # This sets record.request and saves the record, which gives it an id.
            session.begin_queue(folder, name, overwrite, mode, max_quality)
            self.records.insert(0, record)
            self._sessions[record.id] = session
            self._enqueue(record)
            return QUEUED
        job = session.begin_download(folder, name, on_progress, on_status,
                                     overwrite=overwrite, mode=mode,
                                     max_quality=max_quality)
        self.records.insert(0, record)
        self._sessions[record.id] = session
        self.retry.reset()
        self.retry_id = None
        self._started(record)
        return TaggedJob(job, record.id)

    def _started(self, record: DownloadRecord) -> None:
        self._unqueue(record.id)
        self.running[record.id] = RunState()
        record.state = RecordState.UNFINISHED
        record.error_kind, record.error_detail = None, ""
        self._save(record)

    def can_resume(self, record_id: int) -> bool:
        record = self.get(record_id)
        session = self._sessions.get(record_id)
        return (record_id not in self.running and record is not None
                and session is not None and session.state is State.PAUSED
                and record.error_kind not in NOT_RESUMABLE)

    def resume(self, record_id: int, on_progress, on_status) -> "Job | object | None":
        """The user asked to continue (also "Retry" after an error). If another
        download is running, this one is next in line (QUEUED). With the queue
        paused, only this one runs."""
        in_queue = record_id in self.queue
        if not self.can_resume(record_id) or (in_queue and not self.queue_paused):
            return None
        self.stop_retry()
        if in_queue and self.has_slot():
            self._unqueue(record_id)       # started by hand while the queue is paused
        if not self.has_slot():
            self._enqueue(self.get(record_id), priority=True)
            self._mark_waiting(self.get(record_id))
            return QUEUED
        return self._resume(record_id, on_progress, on_status)

    def _mark_waiting(self, record: DownloadRecord) -> None:
        record.state = RecordState.UNFINISHED
        record.error_kind, record.error_detail = None, ""
        self._save(record)

    def _resume(self, record_id: int, on_progress, on_status) -> Job:
        job = self._sessions[record_id].begin_resume(on_progress, on_status)
        self._started(self.get(record_id))
        return TaggedJob(job, record_id)

    def can_start_now(self, record_id: int) -> bool:
        """Is this download only waiting out the website's gap? Then it may
        start before the gap is over (the person asked for it)."""
        record = self.get(record_id)
        return (record is not None and record_id in self.queue
                and self.has_slot() and not self.queue_paused
                and self.hold_for(record) is None and self.gap_left(record) > 0)

    def start_now(self, record_id: int, on_progress, on_status) -> Job | None:
        if not self.can_start_now(record_id):
            return None
        self._unqueue(record_id)
        self.stop_retry()
        return self._resume(record_id, on_progress, on_status)

    def pause(self, record_id: int) -> None:
        if record_id in self.queue:  # takes it out of the queue: Paused
            self._unqueue(record_id)
            return
        run = self.running.get(record_id)
        if run is not None and run.activity is not Activity.CANCELLING:
            run.activity = Activity.PAUSING
            self._sessions[record_id].request_stop()

    def cancel(self, record_id: int) -> Finished | None:
        """Give up on an unfinished download and delete its partial files.

        Returns None if it is still stopping; finish() then reports the result.
        """
        record = self.get(record_id)
        if record is None or not record.is_unfinished:
            return None
        session = self._sessions[record_id]
        if record_id in self.running:
            self.running[record_id].activity = Activity.CANCELLING
            session.cancel()
            return None
        if record_id == self.retry_id:
            self.stop_retry()
        self._unqueue(record_id)
        if session.state is State.PAUSED:
            cleaned = session.cancel()
        else:
            cleaned = self._engine.discard_partial(record.request)
        self._remove(record)
        return Finished(record, removed=True, cleanup_failed=not cleaned)

    def start_again(
        self, record_id: int, on_progress, on_status,
        overwrite: bool = False, name: str | None = None,
    ) -> "Job | object | None":
        """Download from the beginning. None if it can't (see the log). If
        another download is running, this one is next in line (QUEUED)."""
        record = self.get(record_id)
        if (record is None or not record.is_unfinished
                or record_id in self.running):
            return None
        self.stop_retry()
        session = self._sessions[record_id]
        if not self.has_slot():
            if not session.prepare_again(overwrite, name):
                return None
            record.downloaded = record.total = None
            record.total_is_estimate = False
            self._mark_waiting(record)
            self._unqueue(record_id)
            self._enqueue(record, priority=True)
            return QUEUED
        job = session.begin_again(
            on_progress, on_status, overwrite=overwrite, name=name)
        if job is None:
            return None
        record.downloaded = record.total = None
        record.total_is_estimate = False
        self._started(record)
        return TaggedJob(job, record_id)

    def can_change_connection(self, record_id: int) -> bool:
        session = self._sessions.get(record_id)
        return (record_id not in self.running and session is not None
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

    def on_progress(self, progress: Progress, record_id: int | None = None) -> None:
        record_id = self._which(record_id)
        record = self.get(record_id) if record_id is not None else None
        if record is None or self.running[record_id].activity in (
                Activity.PAUSING, Activity.CANCELLING):
            return
        run = self.running[record_id]
        run.activity = Activity.DOWNLOADING
        run.speed, run.eta = progress.speed, progress.eta_seconds
        if progress.downloaded_bytes is not None:
            record.downloaded = progress.downloaded_bytes
            record.total = progress.total_bytes
            record.total_is_estimate = progress.total_is_estimate
        if self._clock() - self._saved_at >= SAVE_PROGRESS_SECONDS:
            self._saved_at = self._clock()
            self._save(record)

    def on_status(self, message: str, record_id: int | None = None) -> None:
        record_id = self._which(record_id)
        if record_id is None or self.running[record_id].activity in (
                Activity.PAUSING, Activity.CANCELLING):
            return
        run = self.running[record_id]
        if message.startswith(("Combining", "Saving")):
            run.activity = Activity.SAVING
            run.speed = run.eta = None
        elif not message.startswith("Downloading"):
            run.activity = Activity.STARTING
            run.speed = run.eta = None

    def finish(self, outcome: Outcome, allow_retry: bool = True,
               record_id: int | None = None) -> Finished | None:
        record_id = self._which(record_id)
        record = self.get(record_id) if record_id is not None else None
        if record is None:
            return None
        session = self._sessions[record.id]
        report = session.finish(outcome)
        self.running.pop(record.id, None)
        site = self._site(record)
        self._last_end[site] = self._clock()
        pausing_for_queue = record.id in self._pausing_for_queue
        self._pausing_for_queue.discard(record.id)

        if outcome.kind is OutcomeKind.COMPLETED:
            self.stop_retry()
            if outcome.result.already_existed:
                if self._renumber(record, outcome.result.path):
                    return Finished(record, renamed=True)
                self._fail(record, ErrorKind.FILE_EXISTS,
                           str(outcome.result.path or ""))
            else:
                self._unknown_failures.pop(site, None)
                self._complete(record, outcome.result.path)
        elif report.cancelled:
            self.stop_retry()
            self._remove(record)
            return Finished(record, removed=True,
                            cleanup_failed=report.cleanup_failed)
        elif outcome.kind is OutcomeKind.STOPPED:
            self.stop_retry()
            self._save(record)
            if pausing_for_queue:  # "Pause queue": first in line afterwards
                self._no_gap.add(record.id)   # the person decides when to resume
                self._enqueue(record, front=True)
        else:
            self._fail(record, outcome.error.kind, outcome.error.detail)
            self._failed_at[record.id] = self._clock()
            if outcome.error.kind is ErrorKind.UNKNOWN:
                self._unknown_failures.setdefault(site, []).append(record.id)
            if not (allow_retry and self._schedule_retry(record, outcome.error.kind)):
                self.retry.stop()
                self.retry_id = None
        return Finished(record)

    def _renumber(self, record: DownloadRecord, existing: Path | None) -> bool:
        """A file with this name appeared. Keep it, and download again under
        "name (1)", or the next free number. False if that can't be done."""
        base = record.request.name or (existing.stem if existing else "")
        if not base:
            return False
        new = self.free_name(record.request.folder, base, record.id)
        if not self._sessions[record.id].prepare_again(name=new):
            return False
        log.info("A file with that name exists; downloading as a numbered name")
        record.renamed_from = base
        record.request = self._sessions[record.id].request
        record.downloaded = record.total = None
        record.total_is_estimate = False
        self._mark_waiting(record)
        self._no_gap.add(record.id)
        self._enqueue(record, front=True)
        return True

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
        record.queue_pos = 0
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
        if (self.holds or self.retry_id is None or not self.retry.waiting
                or not self.has_slot()):
            return None
        if not self._settings.auto_retry:  # turned off during the countdown
            self.stop_retry()
            return None
        if not self.retry.tick():
            return None
        return self._resume(self.retry_id, on_progress, on_status)

    def retry_now(self, record_id: int, on_progress, on_status) -> Job | None:
        if (not self.retry_waiting(record_id) or not self.can_resume(record_id)
                or not self.has_slot()):
            return None
        self.retry.stop()  # this retry still counts
        return self._resume(record_id, on_progress, on_status)

    def stop_retry(self) -> None:
        """Stop counting down. The next retries start a new series."""
        self.retry.reset()
        self.retry_id = None

    # ----- finished downloads -----

    def _remove(self, record: DownloadRecord) -> None:
        self._unqueue(record.id)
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
        for record_id in self.running:
            self._sessions[record_id].request_stop()

    def close(self, outcomes: "Outcome | dict[int, Outcome | None] | None" = None) -> None:
        """Call when the app closes, with the outcomes of the stopped jobs that
        ended ({record id: Outcome}; a single Outcome when one download ran)."""
        self.retry.stop()
        if not self.running:
            return
        if not isinstance(outcomes, dict):
            outcomes = {next(iter(self.running)): outcomes}
        for record_id in list(self.running):
            outcome = outcomes.get(record_id)
            if outcome is not None:
                self.finish(outcome, allow_retry=False, record_id=record_id)
            else:  # it didn't stop in time: it will be shown as paused
                self._save(self.get(record_id))
