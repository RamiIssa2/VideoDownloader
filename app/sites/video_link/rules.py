"""Rules for general video links. No UI code here."""

from app.sites.base import Source, web_host
from app.sites.youtube.rules import is_youtube_link


def is_general_link(url: str) -> bool:
    return web_host(url) is not None and not is_youtube_link(url)


VIDEO_LINK = Source(id="video_link", name="Video link", accepts=is_general_link)
