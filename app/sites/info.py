"""What the app can tell about a website from its link alone."""

from app.sites.base import web_host
from app.sites.youtube.rules import is_youtube_link


def website(url: str) -> tuple[str, str]:
    """(icon id, website name), worked out from the link alone."""
    if is_youtube_link(url):
        return "youtube", "YouTube"
    host = web_host(url) or ""
    return "web", host.removeprefix("www.") or "Website"


def site_key(url: str) -> str:
    """Links with the same key count as the same website for the queue."""
    badge, name = website(url)
    return badge if badge == "youtube" else name.lower()
