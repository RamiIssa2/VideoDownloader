"""What every source provides. No UI code here."""

from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Source:
    id: str                          # stable; saved in settings
    name: str                        # shown in the Source dropdown
    accepts: Callable[[str], bool]   # is this web address meant for this source?
    ytdlp_args: tuple[str, ...] = ()
    # None: retry server errors (502-504) like network errors. A tuple: be
    # careful with this site. No quick second attempt, and automatic retries for
    # these errors happen only after these waits (in seconds).
    server_retry_delays: tuple[int, ...] | None = None


def web_host(url: str) -> str | None:
    """The host of an http(s) address, or None if it isn't one."""
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host:
        return None
    return host.lower().rstrip(".")
