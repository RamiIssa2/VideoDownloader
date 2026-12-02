"""Turn numbers into readable text, for both the window and the command line."""

from app.core.models import Progress, VideoInfo


def format_duration(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def elide_text(text: str, width: int, measure) -> str:
    """Shorten text with "..." at the end to fit width (measure(text) gives
    its width)."""
    if measure(text) <= width:
        return text
    low, high = 0, len(text)
    while low < high:  # the longest start that still fits
        middle = (low + high + 1) // 2
        if measure(text[:middle].rstrip() + "...") <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + "..."


def format_size(size: int) -> str:
    """A size in the unit that suits it. Speeds use this too, with "/s" added."""
    if size < 1024:
        return f"{size:.0f} B"
    if size < 1023.5 * 1024:  # above this it would read "1024 KiB"
        return f"{size / 1024:.0f} KiB"
    if size >= 1_073_741_824:
        return f"{size / 1_073_741_824:.2f} GiB"
    return f"{size / 1_048_576:.1f} MiB"


def format_progress(progress: Progress, separator: str = "  ") -> str:
    percent = progress.percent
    parts = ["?%" if percent is None else f"{percent:.1f}%"]
    if progress.downloaded_bytes is not None:
        size = format_size(progress.downloaded_bytes)
        if progress.total_bytes:
            mark = "~" if progress.total_is_estimate else ""
            size += f" / {mark}{format_size(progress.total_bytes)}"
        parts.append(size)
    if progress.speed:
        parts.append(f"{format_size(int(progress.speed))}/s")
    if progress.eta_seconds is not None:
        parts.append(f"ETA {format_duration(progress.eta_seconds)}")
    return separator.join(parts)


def describe_video(info: VideoInfo) -> str:
    parts = [info.website]
    if info.uploader:
        parts.append(info.uploader)
    if info.duration_seconds is not None:
        parts.append(format_duration(info.duration_seconds))
    if info.video_qualities:
        parts.append(f"up to {info.video_qualities[0]}p")
    return " · ".join(parts)
