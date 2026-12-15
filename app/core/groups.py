"""Playlist groups in the Downloads list. No UI code, so it can be tested.

The videos of a playlist are added together, so they sit next to each other in
the list. A run of neighbouring downloads of the same playlist saved in the same
folder is one group and gets a header row named after the folder. The same
playlist saved in another folder is another group.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.i18n import t
from app.core.models import DownloadRecord, RecordState


@dataclass(frozen=True)
class Group:
    key: int                       # the lowest record id in the group
    playlist_id: str
    title: str                     # the folder name the person chose
    record_ids: tuple[int, ...]


@dataclass(frozen=True)
class Entry:
    """One row of the table: a header (record_id is None) or a download."""
    record_id: int | None
    group: Group | None            # the group it belongs to, if any

    @property
    def is_header(self) -> bool:
        return self.record_id is None


def _same_group(a: DownloadRecord, b: DownloadRecord) -> bool:
    """The same playlist saved in the same folder."""
    return (a.playlist_id == b.playlist_id
            and str(a.request.folder).casefold() == str(b.request.folder).casefold())


def build_entries(records: Iterable[DownloadRecord]) -> list[Entry]:
    """The table rows for the records, newest first as in the list."""
    entries: list[Entry] = []
    run: list[DownloadRecord] = []

    def close() -> None:
        if not run:
            return
        group = Group(
            key=min(r.id for r in run), playlist_id=run[0].playlist_id or "",
            title=run[0].request.folder.name or t("Playlist"),
            record_ids=tuple(r.id for r in run))
        entries.append(Entry(None, group))
        entries.extend(Entry(r.id, group) for r in run)
        run.clear()

    for record in records:
        if (record.playlist_id and run
                and _same_group(run[0], record)):
            run.append(record)
            continue
        close()
        if record.playlist_id:
            run.append(record)
        else:
            entries.append(Entry(record.id, None))
    close()
    return entries


@dataclass(frozen=True)
class Summary:
    text: str            # "5 of 12 finished" (and ", 1 failed")
    percent: float       # 0-100, over all the videos of the group
    remaining: int       # unfinished videos: what "Cancel remaining" cancels


def summarize(records: list[DownloadRecord]) -> Summary:
    total = len(records)
    finished = sum(1 for r in records if not r.is_unfinished)
    failed = sum(1 for r in records if r.state is RecordState.ERROR)
    text = t("{} of {} finished").format(finished, total)
    if failed:
        text += t(", {} failed").format(failed)
    done = sum(100 if not r.is_unfinished else (r.percent or 0) for r in records)
    return Summary(text, done / total if total else 0, total - finished)


def cancel_order(records: list[DownloadRecord], running) -> list[int]:
    """The unfinished videos, the running ones last: the others are removed
    at once, so nothing new starts while the running ones stop. `running` is
    an id, None, or several ids."""
    if running is None:
        running = ()
    elif isinstance(running, int):
        running = (running,)
    ids = [r.id for r in records if r.is_unfinished]
    return [i for i in ids if i not in running] + [i for i in ids if i in running]
