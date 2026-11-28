"""Which page class shows each source. This is the only UI list of sources."""

from app.sites.video_link.page import VideoLinkPage
from app.sites.video_link.rules import VIDEO_LINK
from app.sites.youtube.page import YouTubePage
from app.sites.youtube.rules import YOUTUBE

PAGE_CLASSES = {VIDEO_LINK.id: VideoLinkPage, YOUTUBE.id: YouTubePage}
