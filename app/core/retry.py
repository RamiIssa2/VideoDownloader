"""The countdown for optional automatic retries. No UI code and no timers."""

# Seconds to wait before each automatic retry; after the last, stay paused.
RETRY_DELAYS = (15, 30, 60, 120, 300)


class AutoRetry:
    def __init__(self, delays: tuple[int, ...] = RETRY_DELAYS) -> None:
        self._delays = delays
        self.attempt = 0          # retries scheduled since the last reset
        self.remaining: int | None = None   # seconds; None = not counting

    @property
    def waiting(self) -> bool:
        return self.remaining is not None

    @property
    def total(self) -> int:
        return len(self._delays)

    @property
    def used_up(self) -> bool:
        return self.attempt >= self.total

    def schedule(self) -> bool:
        """Start the next countdown. False if no retries are left."""
        if self.used_up:
            return False
        self.remaining = self._delays[self.attempt]
        self.attempt += 1
        return True

    def tick(self) -> bool:
        """One second passed. True when it is time to retry."""
        if self.remaining is None:
            return False
        self.remaining -= 1
        if self.remaining > 0:
            return False
        self.remaining = None
        return True

    def stop(self) -> None:
        """Stop counting. Used retries stay used."""
        self.remaining = None

    def reset(self) -> None:
        """The user acted, so a new series of retries may start."""
        self.attempt = 0
        self.remaining = None
