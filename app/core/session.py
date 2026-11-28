"""State of the single download in the window. No UI code and no threads of its own.

The UI calls a begin_* method on its main thread. It returns a "job" that the UI
runs in a background thread; the job's Outcome is then passed to finish() back on
the main thread. Only finish() and the begin_* methods change the state.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from app.core.models import (
    ConnectionMode,
    DownloadMode,
    DownloadRequest,
    DownloadResult,
    Progress,
    VideoInfo,
)
from app.engine.errors import EngineError, ErrorKind
from app.engine.process import ProcessStopped
from app.engine.ytdlp import YtDlpEngine

log = logging.getLogger(__name__)

# Older details are not reused: media URLs expire.
INFO_MAX_AGE_SECONDS = 30 * 60


class State(Enum):
    IDLE = "idle"                # no details yet
    FETCHING = "fetching"
    READY = "ready"              # details read; can download
    DOWNLOADING = "downloading"
    PAUSED = "paused"            # stopped or failed; can resume or cancel


class OutcomeKind(Enum):
    FETCHED = "fetched"
    COMPLETED = "completed"
    STOPPED = "stopped"
    FAILED = "failed"


@dataclass(frozen=True)
class Outcome:
    kind: OutcomeKind
    info: VideoInfo | None = None
    result: DownloadResult | None = None
    error: EngineError | None = None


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
    ) -> None:
        self._engine = engine
        self._extra_args = extra_args
        self._clock = clock
        self._stop = threading.Event()
        self._cancel_requested = False
        self._fetch_details: tuple[str, ConnectionMode] | None = None
        self._fetched_at = 0.0
        self.state = State.IDLE
        self.info: VideoInfo | None = None
        self.request: DownloadRequest | None = None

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
                log.error("Failed: %s %s", exc.kind.name, exc.detail)
                return Outcome(OutcomeKind.FAILED, error=exc)
            except Exception:
                log.exception("Unexpected error")
                return Outcome(OutcomeKind.FAILED,
                               error=EngineError(ErrorKind.UNKNOWN))

        return job

    def begin_fetch(self, url: str, connection: ConnectionMode) -> Job:
        self._require(State.IDLE, State.READY)
        self.info = None
        self._fetch_details = (url.strip(), connection)
        job = self._new_job(lambda: Outcome(
            OutcomeKind.FETCHED,
            info=self._engine.get_video_info(
                url, connection, stop=stop, extra_args=self._extra_args)))
        stop = self._stop
        self.state = State.FETCHING
        return job

    def invalidate(self) -> None:
        """The link or connection changed, so the details no longer apply."""
        if self.state is State.READY:
            self.info = None
            self.state = State.IDLE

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
                                       max_quality=max_quality)
        fresh = self._clock() - self._fetched_at < INFO_MAX_AGE_SECONDS
        info_json = self.info.raw_json if fresh else None
        return self._download_job(info_json, on_progress, on_status)

    def begin_resume(
        self,
        on_progress: Callable[[Progress], None],
        on_status: Callable[[str], None],
    ) -> Job:
        self._require(State.PAUSED)
        return self._download_job(None, on_progress, on_status)

    def _download_job(self, info_json, on_progress, on_status) -> Job:
        request = self.request
        job = self._new_job(lambda: Outcome(
            OutcomeKind.COMPLETED,
            result=self._engine.download(
                request, on_progress, on_status, stop=stop, info_json=info_json)))
        stop = self._stop
        self.state = State.DOWNLOADING
        return job

    def request_stop(self) -> None:
        """Stop the download but keep its partial files."""
        if self.state is State.DOWNLOADING:
            self._stop.set()

    def cancel(self) -> bool:
        """Give up on the current work and delete partial files.

        While work is running this only asks it to stop; finish() cleans up.
        Returns False if partial files could not be deleted.
        """
        if self.state in (State.FETCHING, State.DOWNLOADING):
            self._cancel_requested = True
            self._stop.set()
        elif self.state is State.PAUSED:
            self.state = State.READY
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

        self._require(State.DOWNLOADING)
        if outcome.kind is OutcomeKind.COMPLETED:
            # It finished before any stop took effect: keep the file.
            self.state = State.READY
            return Report(outcome)
        if cancelled:
            self.state = State.READY
            cleaned = self._engine.discard_partial(self.request)
            return Report(outcome, True, not cleaned)
        if (outcome.error is not None
                and outcome.error.kind is ErrorKind.PLAYLIST):
            self.state = State.READY
        else:
            self.state = State.PAUSED
        return Report(outcome)
