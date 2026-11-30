"""One progress figure for a download made of several streams.

yt-dlp downloads video and audio one after the other, each counting from zero.
No UI code here.
"""

from dataclasses import replace

from app.core.models import Progress


class ProgressCombiner:
    def __init__(self, parts: list[tuple[str, int | None]]) -> None:
        """parts: (stream id, expected size or None), in download order."""
        self._expected = dict(parts)
        self._seen: dict[str, tuple[int, int | None, bool]] = {}

    def combine(self, progress: Progress) -> Progress:
        part = progress.part_id
        if part not in self._expected:
            return progress  # nothing to combine it with
        downloaded, total = progress.downloaded_bytes, progress.total_bytes
        estimate = progress.total_is_estimate
        if progress.finished:
            downloaded = total or downloaded
        if not total and self._expected[part]:
            total, estimate = self._expected[part], True
        previous = self._seen.get(part, (0, None, False))
        self._seen[part] = (
            previous[0] if downloaded is None else downloaded, total, estimate)

        done, whole, rough = 0, 0, False
        for stream, expected in self._expected.items():
            if stream in self._seen:
                got, size, is_estimate = self._seen[stream]
                done += got
            else:
                size, is_estimate = expected, True
            if size is None or whole is None:
                whole = None  # never show a total with a part missing
            else:
                whole += size
                rough = rough or is_estimate
        if whole is not None:
            whole = max(whole, done)
        eta = None
        if whole and progress.speed:
            eta = int((whole - done) / progress.speed)
        return replace(progress, downloaded_bytes=done, total_bytes=whole,
                       eta_seconds=eta, total_is_estimate=rough and bool(whole))
