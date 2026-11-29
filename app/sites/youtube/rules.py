"""YouTube rules. No UI code here."""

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
