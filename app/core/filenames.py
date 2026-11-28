"""Make a user-chosen file name safe for Windows and for yt-dlp."""

MAX_NAME_LENGTH = 150

# Not allowed by Windows, plus "%" and "$", which yt-dlp can treat as
# template fields or environment variables.
_REPLACED = set('<>:"/\\|?*%$')
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{prefix}{n}" for prefix in ("COM", "LPT") for n in range(1, 10)
}


def sanitize_filename(name: str) -> str:
    """Return a safe name without extension, or "" if nothing usable is left."""
    cleaned = "".join("_" if c in _REPLACED or ord(c) < 32 else c for c in name)
    # A leading "~" would expand to the home folder.
    cleaned = cleaned.strip().lstrip("~").strip()
    cleaned = cleaned[:MAX_NAME_LENGTH].rstrip(". ")
    if not cleaned.strip("._ "):
        return ""
    if cleaned.split(".")[0].rstrip().upper() in _RESERVED:
        cleaned = "_" + cleaned
    return cleaned
