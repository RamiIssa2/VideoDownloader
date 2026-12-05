"""Reading one video's details at a time, with a short wait between reads.

No UI code. The wait protects the website: reading many videos in a burst makes a
temporary block more likely. The first read after a quiet time starts at once;
the next ones start when the wait since the last read has passed.
"""

from collections.abc import Callable


class ReadQueue:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._waiting: list[int] = []        # positions, in the order asked
        self._reading: int | None = None
        self._last_end: float | None = None  # when the last read ended

    def add(self, position: int) -> None:
        if position != self._reading and position not in self._waiting:
            self._waiting.append(position)

    def cancel(self, position: int) -> bool:
        """Cancel a read that hasn't started. False if it already has."""
        if position in self._waiting:
            self._waiting.remove(position)
            return True
        return False

    def cancel_all(self) -> list[int]:
        cancelled, self._waiting = self._waiting, []
        return cancelled

    @property
    def reading(self) -> int | None:
        return self._reading

    def is_waiting(self, position: int) -> bool:
        return position in self._waiting

    def seconds_left(self, wait_seconds: int) -> int:
        """Seconds until the next read may start (0: now)."""
        if self._last_end is None or wait_seconds <= 0:
            return 0
        left = wait_seconds - (self._clock() - self._last_end)
        return max(0, int(left) + (0 if left == int(left) else 1))

    def next_to_start(self, wait_seconds: int) -> int | None:
        """The position to read now, if one is due; it counts as reading."""
        if self._reading is not None or not self._waiting:
            return None
        if self.seconds_left(wait_seconds) > 0:
            return None
        self._reading = self._waiting.pop(0)
        return self._reading

    def finish(self) -> None:
        self._reading = None
        self._last_end = self._clock()
