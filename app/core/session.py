"""State of the single download in the window. No UI code and no threads of its own.

The UI calls a begin_* method on its main thread. It returns a "job" that the UI
runs in a background thread; the job's Outcome is then passed to finish() back on
the main thread. Only finish() and the begin_* methods change the state.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

from app.core.models import (
    ConnectionMode,
    DownloadMode,
    DownloadRequest,
    DownloadResult,
    PendingDownload,
    Progress,
    StreamPin,
    VideoInfo,
)
from app.core.selection import has_audio_only_stream
from app.engine.errors import EngineError, ErrorKind
from app.engine.process import ProcessStopped
from app.engine.ytdlp import YtDlpEngine

log = logging.getLogger(__name__)

# Older details are not reused: media URLs expire.
INFO_MAX_AGE_SECONDS = 30 * 60
# Details the person asked to read in a playlist are used when the video's turn
# comes, if they are not older than this.
PREFETCH_MAX_AGE_SECONDS = 60 * 60


class State(Enum):
    IDLE = "idle"                # no details yet
    FETCHING = "fetching"
    CHECKING = "checking"        # looking for a file with the same name
    READY = "ready"              # details read; can download
    DOWNLOADING = "downloading"
    PAUSED = "paused"            # stopped or failed; can resume or cancel


class OutcomeKind(Enum):
    FETCHED = "fetched"
    CHECKED = "checked"
    COMPLETED = "completed"
    STOPPED = "stopped"
    FAILED = "failed"


@dataclass(frozen=True)
class Outcome:
    kind: OutcomeKind
    info: VideoInfo | None = None
    result: DownloadResult | None = None
    error: EngineError | None = None
    existing: Path | None = None  # a file the new download would clash with


@dataclass(frozen=True)
class Report:
    """What happened, after the session has applied it."""

    outcome: Outcome
    cancelled: bool = False
    cleanup_failed: bool = False


Job = Callable[[], Outcome]


class DownloadSession:
    def __init__(
        self,
        engine: YtDlpEngine,
        clock: Callable[[], float] = time.monotonic,
        extra_args: tuple[str, ...] = (),
        store=None,              # saves the unfinished download (PendingStore)
        source_id: str = "",
        quick_server_retry: bool = True,
    ) -> None:
        self._quick_server_retry = quick_server_retry
        self._store = store
        self._source_id = source_id
        self.title = ""
        self._engine = engine
        self._extra_args = extra_args
        self._clock = clock
        self._stop = threading.Event()
        self._cancel_requested = False
        self._fetch_details: tuple[str, ConnectionMode] | None = None
        self._fetched_at = 0.0
        self._prefetched: tuple[str, float] | None = None
        self.state = State.IDLE
        self.info: VideoInfo | None = None
        self.request: DownloadRequest | None = None
        self.prefer_mp3 = True    # the person's choice for audio-only downloads

    def _require(self, *states: State) -> None:
        if self.state not in states:
            raise RuntimeError(f"Not allowed while {self.state.value}")

    def _new_job(self, work: Job) -> Job:
        self._stop = threading.Event()
        self._cancel_requested = False

        def job() -> Outcome:
            try:
                return work()
            except ProcessStopped:
                return Outcome(OutcomeKind.STOPPED)
            except EngineError as exc:
                # A playlist link is not a failure: its list is the answer.
                (log.info if exc.kind is ErrorKind.PLAYLIST else log.error)(
                    "Failed: %s %s", exc.kind.name, exc.detail)
                return Outcome(OutcomeKind.FAILED, error=exc)
            except Exception:
                log.exception("Unexpected error")
                return Outcome(OutcomeKind.FAILED,
                               error=EngineError(ErrorKind.UNKNOWN))

        return job

    def begin_fetch(self, url: str, connection: ConnectionMode,
                    playlist: bool = False) -> Job:
        self._require(State.IDLE, State.READY)
        self.info = None
        self._fetch_details = (url.strip(), connection)
        job = self._new_job(lambda: Outcome(
            OutcomeKind.FETCHED,
            info=self._engine.get_video_info(
                url, connection, stop=stop, extra_args=self._extra_args,
                playlist=playlist)))
        stop = self._stop
        self.state = State.FETCHING
        return job

    def read_other(self, url: str, connection: ConnectionMode, stop=None) -> VideoInfo:
        """Read another video's details with this site's options. Changes
        nothing in this session (used by the playlist list)."""
        return self._engine.get_video_info(
            url, connection, stop=stop, extra_args=self._extra_args)

    def set_prefetched(self, info: VideoInfo, age_seconds: float) -> None:
        """Details read age_seconds ago, to use instead of reading them at the
        video's turn. Kept in memory only."""
        self._prefetched = ((info.raw_json, self._clock() - max(0.0, age_seconds))
                            if info.raw_json else None)

    def invalidate(self) -> None:
        """The link or connection changed, so the details no longer apply."""
        if self.state is State.READY:
            self.info = None
            self.state = State.IDLE

    def _wants_mp3(self, mode: DownloadMode) -> bool:
        """Audio is saved as MP3 when the person prefers it, and always when the
        site has no audio-only file (the format can't be known in advance then)."""
        if mode is not DownloadMode.AUDIO_ONLY:
            return False
        return self.prefer_mp3 or not has_audio_only_stream(self.info)

    def begin_download(
        self,
        folder: Path,
        name: str | None,
        on_progress: Callable[[Progress], None],
        on_status: Callable[[str], None],
        overwrite: bool = False,
        mode: DownloadMode = DownloadMode.VIDEO_AUDIO,
        max_quality: int | None = None,
    ) -> Job:
        self._require(State.READY)
        url, connection = self._fetch_details
        self.request = DownloadRequest(url, folder, name or None,
                                       connection=connection,
                                       extra_args=self._extra_args,
                                       overwrite=overwrite, mode=mode,
                                       max_quality=max_quality,
                                       audio_mp3=self._wants_mp3(mode))
        self.title = self.info.title
        self._save()
        fresh = self._clock() - self._fetched_at < INFO_MAX_AGE_SECONDS
        info_json = self.info.raw_json if fresh else None
        return self._download_job(info_json, on_progress, on_status, fresh=True)

    def begin_queue(
        self,
        folder: Path,
        name: str | None,
        overwrite: bool = False,
        mode: DownloadMode = DownloadMode.VIDEO_AUDIO,
        max_quality: int | None = None,
    ) -> None:
        """Keep this download for later: it is shown as paused until the queue
        starts it. Requests nothing; when its turn comes, the details are read
        again."""
        self._require(State.READY)
        url, connection = self._fetch_details
        self.request = DownloadRequest(url, folder, name or None,
                                       connection=connection,
                                       extra_args=self._extra_args,
                                       overwrite=overwrite, mode=mode,
                                       max_quality=max_quality,
                                       audio_mp3=self._wants_mp3(mode))
        self.title = self.info.title
        self.state = State.PAUSED
        self._save()

    def begin_check(
        self,
        folder: Path,
        name: str | None,
        mode: DownloadMode = DownloadMode.VIDEO_AUDIO,
        max_quality: int | None = None,
    ) -> Job:
        """Look for a file with the same name before downloading anything."""
        self._require(State.READY)
        url, connection = self._fetch_details
        request = DownloadRequest(url, folder, name or None, connection=connection,
                                  extra_args=self._extra_args, mode=mode,
                                  max_quality=max_quality,
                                  audio_mp3=self._wants_mp3(mode))
        info_json = self.info.raw_json
        job = self._new_job(lambda: Outcome(
            OutcomeKind.CHECKED,
            existing=self._engine.find_existing(request, info_json, stop)))
        stop = self._stop
        self.state = State.CHECKING
        return job

    @property
    def connection(self) -> ConnectionMode:
        """The connection the details were read over."""
        return self._fetch_details[1] if self._fetch_details else ConnectionMode.SYSTEM_PROXY

    @property
    def link(self) -> str:
        """The link the details were read from."""
        return self._fetch_details[0] if self._fetch_details else ""

    @property
    def source_id(self) -> str:
        return self._source_id

    def attach_store(self, store) -> None:
        """Where to save this download from now on."""
        self._store = store

    def restore(self, pending: PendingDownload) -> None:
        """Show a download saved by an earlier run as paused. Requests nothing."""
        self._require(State.IDLE)
        self.request = replace(pending.request, extra_args=self._extra_args)
        self.title = pending.title
        self.state = State.PAUSED

    def set_connection(self, connection: ConnectionMode) -> None:
        """The user changed the connection of a paused download."""
        self._require(State.PAUSED)
        if connection is self.request.connection:
            return
        self.request = replace(self.request, connection=connection)
        # Details read over the old connection must never start a new download:
        # it would use that connection while the window shows the new one.
        self.info = None
        self._fetch_details = None
        self._save()

    def begin_resume(
        self,
        on_progress: Callable[[Progress], None],
        on_status: Callable[[str], None],
    ) -> Job:
        self._require(State.PAUSED)
        # A download that never got as far as choosing streams (it waited in
        # the queue) reads its details first, like a new one, so that its size
        # and percentage are known from the start.
        details = None
        prefetched, self._prefetched = self._prefetched, None  # used only once
        if (prefetched is not None and not self.request.streams
                and self._clock() - prefetched[1] < PREFETCH_MAX_AGE_SECONDS):
            details = prefetched[0]
        return self._download_job(details, on_progress, on_status, resume=True,
                                  read_first=not self.request.streams)

    def begin_again(
        self,
        on_progress: Callable[[Progress], None],
        on_status: Callable[[str], None],
        overwrite: bool = False,
        name: str | None = None,
    ) -> Job | None:
        """Download the same request from the beginning. Returns None, changing
        nothing, if the old partial files can't be deleted."""
        if not self.prepare_again(overwrite, name):
            return None
        return self._download_job(None, on_progress, on_status)

    def prepare_again(self, overwrite: bool = False, name: str | None = None) -> bool:
        """Delete the partial files and set up a fresh start, without starting.
        The download then waits as paused. False, changing nothing, if the old
        partial files can't be deleted."""
        if self.request is None:
            raise RuntimeError("There is no download to start again")
        self._require(State.IDLE, State.READY, State.PAUSED)
        if not self._engine.discard_partial(self.request):
            return False
        if name is not None:  # a new name never inherits "overwrite"
            self.request = replace(self.request, name=name, overwrite=False)
        self.request = replace(self.request, streams=(),
                               overwrite=overwrite or self.request.overwrite)
        self.state = State.PAUSED
        self._save()
        return True

    def _download_job(
        self, info_json, on_progress, on_status, resume=False, fresh=False,
        read_first=False,
    ) -> Job:
        request = self.request

        def remember(pins: tuple[StreamPin, ...]) -> None:
            # Runs on the download thread, before any data arrives. The main
            # thread doesn't change the request while a download runs.
            self.request = replace(self.request, streams=pins)
            self._save()

        def work() -> Outcome:
            details = info_json
            if read_first and details is None:
                on_status("Reading details...")
                details = self._engine.get_video_info(
                    request.url, request.connection, stop,
                    request.extra_args).raw_json
            return Outcome(
                OutcomeKind.COMPLETED,
                result=self._engine.download(
                    request, on_progress, on_status, stop=stop,
                    info_json=details, on_streams=remember, resume=resume,
                    fresh=fresh, quick_server_retry=self._quick_server_retry))

        job = self._new_job(work)
        stop = self._stop
        self.state = State.DOWNLOADING
        return job

    def _save(self) -> None:
        if self._store is not None:
            self._store.save(
                PendingDownload(self._source_id, self.title, self.request))

    def _forget(self) -> None:
        if self._store is not None:
            self._store.clear()

    def _resting_state(self) -> State:
        return State.READY if self.info is not None else State.IDLE

    def request_stop(self) -> None:
        """Stop the download but keep its partial files."""
        if self.state is State.DOWNLOADING:
            self._stop.set()

    def cancel(self) -> bool:
        """Give up on the current work and delete partial files.

        While work is running this only asks it to stop; finish() cleans up.
        Returns False if partial files could not be deleted.
        """
        if self.state in (State.FETCHING, State.CHECKING, State.DOWNLOADING):
            self._cancel_requested = True
            self._stop.set()
        elif self.state is State.PAUSED:
            self.state = self._resting_state()
            self._forget()
            return self._engine.discard_partial(self.request)
        return True

    def finish(self, outcome: Outcome) -> Report:
        """Apply a job's outcome. Call on the same thread as the begin_* methods."""
        cancelled = self._cancel_requested
        self._cancel_requested = False

        if self.state is State.FETCHING:
            if outcome.kind is OutcomeKind.FETCHED and not cancelled:
                self.info = outcome.info
                self._fetched_at = self._clock()
                self.state = State.READY
            else:
                self.state = State.IDLE
            return Report(outcome, cancelled)

        if self.state is State.CHECKING:
            self.state = State.READY
            return Report(outcome, cancelled)

        self._require(State.DOWNLOADING)
        if outcome.kind is OutcomeKind.COMPLETED:
            # It finished before any stop took effect: keep the file.
            self.state = self._resting_state()
            self._forget()
            return Report(outcome)
        if cancelled:
            self.state = self._resting_state()
            self._forget()
            cleaned = self._engine.discard_partial(self.request)
            return Report(outcome, True, not cleaned)
        if (outcome.error is not None
                and outcome.error.kind is ErrorKind.PLAYLIST):
            self.state = self._resting_state()
            self._forget()
        else:
            self.state = State.PAUSED
        return Report(outcome)
