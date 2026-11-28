"""The list of sources, in dropdown order. Register new ones here and in pages.py."""

from app.sites.base import Source
from app.sites.video_link.rules import VIDEO_LINK
from app.sites.youtube.rules import YOUTUBE

SOURCES: tuple[Source, ...] = (VIDEO_LINK, YOUTUBE)


def get_source(source_id: str) -> Source:
    """The source with this id; the first one if the id is unknown."""
    return next((s for s in SOURCES if s.id == source_id), SOURCES[0])


def source_for(url: str) -> Source | None:
    """The source meant for this link, or None if it isn't a web address."""
    return next((s for s in SOURCES if s.accepts(url)), None)
