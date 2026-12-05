"""What can be downloaded from a video, and roughly how big it will be.

No UI code. The choice of streams for a download is made by yt-dlp itself (see
the engine); estimate_size() only imitates it to show an approximate size.
"""

from app.core.models import DownloadMode, FormatInfo, VideoInfo

DEFAULT_MAX_QUALITY = 1080

# yt-dlp's codec preference, best first.
_VIDEO_CODECS = (("av01", "av1"), ("vp09.02", "vp9.2"), ("vp9", "vp09"),
                 ("hev", "hvc", "h265"), ("avc", "h264"), ("vp8",))
_AUDIO_CODECS = (("flac", "alac"), ("wav",), ("opus",), ("vorbis",),
                 ("aac",), ("mp4a",), ("mp3",))


def available_modes(info: VideoInfo) -> list[DownloadMode]:
    """The download types this video offers. Unknown streams are given the
    benefit of the doubt, except for "video without audio"."""
    modes = []
    if any(f.vcodec != "none" for f in info.formats):
        modes.append(DownloadMode.VIDEO_AUDIO)
    if any(f.acodec != "none" for f in info.formats):
        modes.append(DownloadMode.AUDIO_ONLY)
    # Only when the site has a separate stream without audio: we don't convert.
    if any(_is_video_only(f) for f in info.formats):
        modes.append(DownloadMode.VIDEO_ONLY)
    return modes


def has_audio_only_stream(info: VideoInfo) -> bool:
    """Does the site offer sound on its own? If not, audio has to be taken out
    of a video file."""
    return any(f.vcodec == "none" and f.has_audio for f in info.formats)


def qualities(info: VideoInfo, mode: DownloadMode) -> list[int]:
    """Quality choices for a type, highest first. Empty for audio only."""
    if mode is DownloadMode.AUDIO_ONLY:
        return []
    return sorted(
        {f.quality for f in info.formats
         if f.has_video and f.quality
         and (mode is not DownloadMode.VIDEO_ONLY or _is_video_only(f))},
        reverse=True,
    )


def default_quality(choices: list[int]) -> int | None:
    """The best quality up to 1080p; if all are higher, the lowest one."""
    if not choices:
        return None
    return next((q for q in choices if q <= DEFAULT_MAX_QUALITY), min(choices))


def estimate_size(
    info: VideoInfo, mode: DownloadMode, quality: int | None,
    output: str = "original",
) -> int | None:
    """Approximate download size in bytes, or None if it can't be known."""
    chosen = _likely_streams(info, mode, quality, output)
    if not chosen or any(not f.size_bytes for f in chosen):
        return None  # never show a total with a part missing
    return int(sum(f.size_bytes for f in chosen))


def _is_h264(f: FormatInfo) -> bool:
    return (f.vcodec or "").lower().startswith(("avc", "h264"))


def _is_aac(f: FormatInfo) -> bool:
    return (f.acodec or "").lower().startswith(("mp4a", "aac"))


def _likely_streams(
    info: VideoInfo, mode: DownloadMode, quality: int | None,
    output: str = "original",
) -> list[FormatInfo]:
    formats = info.formats
    audio_only = [f for f in formats if f.vcodec == "none" and f.has_audio]
    if mode is DownloadMode.AUDIO_ONLY:
        if audio_only:
            return [max(audio_only, key=_audio_rank)]
        # No separate audio: yt-dlp takes the sound out of the smallest video
        # that has any ("w").
        others = [f for f in formats if f.acodec != "none"]
        return [min(others, key=_video_rank)] if others else []

    videos = [f for f in formats if f.has_video]
    if mode is DownloadMode.VIDEO_ONLY:
        videos = [f for f in videos if _is_video_only(f)]
    if output == "mp4":
        # MP4 prefers H.264 (and AAC sound) when the site offers them.
        videos = [f for f in videos if _is_h264(f)] or videos
        aac = [f for f in audio_only if _is_aac(f)]
        audio_only = aac or audio_only
    video = _pick_video(videos, quality)
    if video is None:
        # e.g. a direct file link whose codecs aren't reported
        return [formats[0]] if len(formats) == 1 else []
    if mode is DownloadMode.VIDEO_ONLY or video.acodec != "none":
        return [video]
    if audio_only:
        return [video, max(audio_only, key=_audio_rank)]
    # No separate audio: yt-dlp falls back to a file that has both.
    combined = _pick_video([f for f in videos if f.has_audio], quality)
    return [combined or video]


def _pick_video(videos: list[FormatInfo], quality: int | None) -> FormatInfo | None:
    if quality is not None:
        sized = [f for f in videos if f.quality]
        if sized:
            below = [f.quality for f in sized if f.quality <= quality]
            level = max(below) if below else min(f.quality for f in sized)
            videos = [f for f in sized if f.quality == level]
    return max(videos, key=_video_rank, default=None)


def _is_video_only(f: FormatInfo) -> bool:
    return f.has_video and f.acodec == "none"


def _codec_rank(codec: str | None, order: tuple[tuple[str, ...], ...]) -> int:
    name = (codec or "").lower()
    for position, prefixes in enumerate(order):
        if name.startswith(prefixes):
            return len(order) - position
    return 0


def _video_rank(f: FormatInfo) -> tuple:
    return (f.language_preference, f.source_quality, f.quality or 0, f.fps or 0,
            _codec_rank(f.vcodec, _VIDEO_CODECS), f.bitrate or 0)


def _audio_rank(f: FormatInfo) -> tuple:
    return (f.language_preference, f.source_quality,
            _codec_rank(f.acodec, _AUDIO_CODECS), f.size_bytes or 0)
