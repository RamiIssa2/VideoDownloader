"""What each row of the Downloads table shows. No UI code, so it can be tested."""

import time
from dataclasses import dataclass
from enum import Enum

from app.core.formatting import format_duration, format_size
from app.core.manager import Activity, DownloadManager
from app.core.messages import error_text
from app.core.models import ConnectionMode, DownloadRecord, RecordState
from app.engine.errors import ErrorKind
from app.i18n import t
from app.sites.info import website  # noqa: F401  (also imported from here)

DASH = "—"


class Action(Enum):
    CANCEL = "Cancel"
    DELETE = "Remove or delete"
    PAUSE = "Pause"
    RESUME = "Resume"
    RETRY = "Retry"
    START = "Start now"
    FOLDER = "Show in folder"


class Bar(Enum):
    NONE = "none"
    ACTIVE = "active"    # blue
    PAUSED = "paused"    # grey
    BUSY = "busy"        # blue, moving: working with no known percentage


@dataclass(frozen=True)
class Row:
    first: Action                  # first button column
    second: Action                 # second button column
    second_enabled: bool
    second_hint: str
    name: str
    badge: str                     # which website icon
    website: str
    status: str
    bar: Bar = Bar.NONE
    bar_percent: float = 0
    is_error: bool = False         # the status text opens the error popup
    percent: str = DASH
    can_open: bool | None = None   # None: no Open button (unfinished)
    size: str = DASH
    speed: str = DASH
    time: str = DASH
    note: str = ""                # extra hover text


def finished_time(when: float | None, now: float | None = None) -> str:
    if not when:
        return DASH
    then = time.localtime(when)
    today = time.localtime(time.time() if now is None else now)
    year = "" if then.tm_year == today.tm_year else f" {then.tm_year}"
    return (f"{then.tm_mday} {time.strftime('%b', then)}{year}, "
            f"{time.strftime('%H:%M', then)}")


def record_error(record: DownloadRecord) -> tuple[str, str]:
    """The saved error as (short message, extra details)."""
    try:
        kind = ErrorKind[record.error_kind]
    except KeyError:
        kind = ErrorKind.UNKNOWN
    return error_text(kind, record.error_detail, record.request.connection)


def build_row(
    record: DownloadRecord, manager: DownloadManager, missing: bool = False
) -> Row:
    badge, site = website(record.request.url)
    name = (record.file_path.stem if record.file_path
            else record.request.name or record.title)
    note = (t("Renamed from “{}”: a file with that name appeared."
              ).format(record.renamed_from) if record.renamed_from else "")
    common = dict(name=name, badge=badge, website=site, note=note)

    if not record.is_unfinished:
        return Row(
            first=Action.DELETE, second=Action.FOLDER, second_hint="",
            second_enabled=(record.file_path is not None
                            and record.file_path.parent.is_dir()),
            status=t("File not found") if missing else t("Complete"),
            can_open=not missing,
            size=DASH if record.size is None else format_size(record.size),
            time=finished_time(record.finished), **common)

    percent = record.percent
    size = DASH
    if record.downloaded is not None:
        size = format_size(record.downloaded)
        if record.total:
            mark = "~" if record.total_is_estimate else ""
            size += f" / {mark}{format_size(record.total)}"
    common.update(
        first=Action.CANCEL, size=size,
        percent=DASH if percent is None else f"{int(percent)}%",
        bar_percent=percent or 0)
    ip_note = (" " + t("(Direct: may expose your own IP address)")
               if record.request.connection is ConnectionMode.DIRECT else "")

    run = manager.running.get(record.id)
    if run is not None:
        activity = run.activity
        stopping = activity in (Activity.PAUSING, Activity.CANCELLING)
        status, bar = "", Bar.ACTIVE
        speed = time_left = DASH
        if activity is Activity.DOWNLOADING:
            if percent is None:
                status, bar = t("Downloading"), Bar.BUSY
            if run.speed:
                speed = f"{format_size(int(run.speed))}/s"
            if run.eta is not None:
                time_left = format_duration(run.eta)
        elif activity is Activity.PAUSING:
            status, bar = t("Pausing"), Bar.PAUSED
        else:
            bar = Bar.BUSY
            status = t({Activity.STARTING: "Starting",
                        Activity.SAVING: "Combining/Saving",
                        Activity.CANCELLING: "Cancelling"}[activity])
        return Row(second=Action.PAUSE, second_enabled=not stopping,
                   second_hint="", status=status, bar=bar, speed=speed,
                   time=time_left, **common)

    # Not running. If every slot is taken, it waits for its turn.
    if manager.running and not manager.has_slot():
        ip_note += " " + t("(waits for a free place)")
    if manager.is_waiting(record.id):
        hold = manager.hold_for(record)
        left = manager.gap_left(record)
        if hold is not None:
            status = t("On hold")
        elif left:
            status = t("Waiting {} s").format(left)
        else:
            status = t("Waiting")
        paused_bar = Bar.PAUSED if record.downloaded is not None else Bar.NONE
        if manager.queue_paused and hold is None:
            # "Pause queue": everything waiting is paused; each can be resumed.
            return Row(second=Action.RESUME, second_enabled=True,
                       second_hint=ip_note, status=t("Paused"),
                       bar=Bar.PAUSED if record.downloaded is not None else Bar.NONE,
                       **common)
        if manager.can_start_now(record.id):
            return Row(second=Action.START, second_enabled=True,
                       second_hint=" " + t("(skips the rest of the wait)"),
                       status=status, bar=paused_bar, **common)
        return Row(second=Action.PAUSE, second_enabled=True, second_hint="",
                   status=status, bar=paused_bar, **common)
    if manager.retry_waiting(record.id):
        return Row(second=Action.RETRY, second_enabled=True, second_hint=ip_note,
                   status=t("Retrying in {} s").format(manager.retry.remaining),
                   bar=Bar.PAUSED, **common)
    if record.state is RecordState.ERROR:
        return Row(second=Action.RETRY, second_enabled=True, second_hint=ip_note,
                   status=t("Error"), is_error=True, **common)
    return Row(second=Action.RESUME, second_enabled=True, second_hint=ip_note,
               status=t("Paused"), bar=Bar.PAUSED, **common)
