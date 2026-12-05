"""Output formats: what a download is saved as. No UI code.

Video types: original (as downloaded), mp4 (the most compatible streams), mkv
(repackaged, nothing re-encoded). Audio only: original, mp3, m4a, opus.
"""

from app.core.models import DownloadMode, VideoInfo
from app.core.selection import has_audio_only_stream

ORIGINAL = "original"
VIDEO_FORMATS = (ORIGINAL, "mp4", "mkv")
AUDIO_FORMATS = (ORIGINAL, "mp3", "m4a", "opus")
DEFAULT_AUDIO = "mp3"
DEFAULT_VIDEO = ORIGINAL

LABELS = {
    ORIGINAL: "Original",
    "mp4": "MP4 (most compatible)",
    "mkv": "MKV",
    "mp3": "MP3",
    "m4a": "M4A",
    "opus": "Opus",
}


def label(output: str | None) -> str:
    """The name of a format; anything unknown (or none) is Original."""
    return LABELS.get(output or ORIGINAL, LABELS[ORIGINAL])


def formats_for(mode: DownloadMode) -> tuple[str, ...]:
    return AUDIO_FORMATS if mode is DownloadMode.AUDIO_ONLY else VIDEO_FORMATS


def default_for(mode: DownloadMode, audio_default: str = DEFAULT_AUDIO) -> str:
    if mode is DownloadMode.AUDIO_ONLY:
        return audio_default if audio_default in AUDIO_FORMATS else DEFAULT_AUDIO
    return DEFAULT_VIDEO


def valid_for(mode: DownloadMode, output: str | None) -> str:
    """The format if it suits the type, otherwise Original."""
    return output if output in formats_for(mode) else ORIGINAL


def resolve(mode: DownloadMode, output: str | None, info: VideoInfo | None) -> str:
    """The format a download really uses. Audio from a site that has no audio-only
    file is always MP3 when the choice is Original: the sound is taken out of a
    video file and its format can't be known in advance."""
    output = valid_for(mode, output)
    if (mode is DownloadMode.AUDIO_ONLY and output == ORIGINAL
            and info is not None and not has_audio_only_stream(info)):
        return "mp3"
    return output


def same_format(a: str | None, b: str | None) -> bool:
    """Could two downloads end up as the same file? Original may become
    anything, so it matches every format."""
    a, b = a or ORIGINAL, b or ORIGINAL
    return a == b or ORIGINAL in (a, b)


def extension(output: str | None) -> str | None:
    """The file extension a format gives; None for Original (not known)."""
    return output if output and output != ORIGINAL else None


def note(mode: DownloadMode, output: str) -> str:
    """A short note about what the choice does to quality; "" if nothing."""
    if mode is DownloadMode.AUDIO_ONLY:
        if output == "mp3":
            return ("Converting to MP3 re-encodes the sound and loses a little "
                    "quality.")
        if output in ("m4a", "opus"):
            return (f"The sound is only repackaged when it is already "
                    f"{'AAC' if output == 'm4a' else 'Opus'}; otherwise it is "
                    "re-encoded and loses a little quality.")
        return ""
    if output == "mp4":
        return ("MP4 prefers streams most players accept. On YouTube that means "
                "up to 1080p.")
    if output == "mkv":
        return "The streams are repackaged in MKV. Nothing is re-encoded."
    return ""
