"""YouTube rules. No UI code here."""

from enum import Enum
from urllib.parse import parse_qs, urlsplit

from app.sites.base import Source, web_host

_DOMAINS = ("youtube.com", "youtu.be", "youtube-nocookie.com")


def is_youtube_link(url: str) -> bool:
    host = web_host(url)
    # Exact domain or a real subdomain: "notyoutube.com" must not match.
    return host is not None and any(
        host == domain or host.endswith("." + domain) for domain in _DOMAINS)


YOUTUBE = Source(
    id="youtube",
    name="YouTube",
    accepts=is_youtube_link,
    # Fewer requests: skip the extra HLS stream lists. Trade-off: formats offered
    # only through HLS (e.g. some live streams) won't be listed.
    ytdlp_args=("--extractor-args", "youtube:skip=hls"),
    server_retry_delays=(60, 300),
)


class LinkKind(Enum):
    VIDEO = "video"          # a video (or anything that is not a playlist)
    LIST = "list"            # a playlist page
    BOTH = "both"            # a video opened from a playlist


def link_kind(url: str) -> tuple[LinkKind, str | None]:
    """What a YouTube link points to, and its playlist id. Reads the address
    only; nothing is requested."""
    try:
        parts = urlsplit(url.strip())
        query = parse_qs(parts.query)
    except ValueError:
        return LinkKind.VIDEO, None
    list_id = (query.get("list") or [None])[0]
    if not list_id:
        return LinkKind.VIDEO, None
    on_page = parts.path.rstrip("/") == "/playlist"
    has_video = bool(query.get("v")) or (
        (web_host(url) or "").endswith("youtu.be") and parts.path.strip("/") != "")
    if on_page or not has_video:
        return LinkKind.LIST, list_id
    return LinkKind.BOTH, list_id


def unsupported_list(list_id: str | None) -> str | None:
    """Why a playlist can't be used, from its id alone; None if it can."""
    if not list_id:
        return None
    if list_id.startswith("RD"):
        return ("This is a YouTube Mix: an endless list made for you. Mixes "
                "aren't supported.")
    if list_id in ("WL", "LL", "LM") or list_id.startswith("FL"):
        return ("Watch later and Liked videos need a sign-in, and this app "
                "doesn't use account cookies. Put the videos in a normal "
                "playlist and set it to Unlisted to download them.")
    return None
