"""One progress figure for a download made of several streams.

yt-dlp downloads video and audio one after the other, each counting from zero.
No UI code here.
"""

from dataclasses import replace

from app.core.models import Progress


# yt-dlp guesses the size of fragmented streams (HLS, DASH) from the fragments
# seen so far, and the guess moves with every fragment. A guess is only
# replaced when it is clearly different, so the total does not flicker. When
# the details gave a size for the stream, that is used instead (see _planned).
GUESS_TOLERANCE = 0.15


class ProgressCombiner:
    def __init__(self, parts: list[tuple[str, int | None]]) -> None:
        """parts: (stream id, expected size or None), in download order."""
        self._expected = dict(parts)
        self._seen: dict[str, tuple[int, int | None, bool]] = {}
        self._held: dict[str | None, int] = {}

    def _planned(self, progress: Progress) -> Progress:
        """Prefer the size from the video's details to yt-dlp's moving guess.
        An exact size from yt-dlp always wins."""
        expected = self._expected.get(progress.part_id)
        if not expected or (progress.total_bytes and not progress.total_is_estimate):
            return progress
        done = progress.downloaded_bytes or 0
        return replace(progress, total_bytes=max(expected, done),
                       total_is_estimate=True)

    def _steady(self, progress: Progress) -> Progress:
        """Keep an estimated total steady (never below what is downloaded)."""
        if not progress.total_is_estimate or not progress.total_bytes:
            return progress
        key, guess = progress.part_id, progress.total_bytes
        held = self._held.get(key)
        done = progress.downloaded_bytes or 0
        if (held is None or abs(guess - held) > GUESS_TOLERANCE * held
                or done > held):
            held = max(guess, done)
            self._held[key] = held
        return replace(progress, total_bytes=held)

    def combine(self, progress: Progress) -> Progress:
        progress = self._steady(self._planned(progress))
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
