"""Application logging: size-limited files with sensitive details removed."""

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

LOG_FILE_NAME = "app.log"
MAX_BYTES = 1_000_000
BACKUP_COUNT = 9          # with the current file: 10 files of 1 MB

# Query parameters that identify content and are safe to keep in a log.
_SAFE_QUERY_KEYS = {"v", "list", "index", "t"}
# Hosts whose URL *paths* can also carry signatures or the user's IP address.
_SENSITIVE_PATH_HOSTS = ("googlevideo.com",)

_URL_RE = re.compile(r"https?://[^\s'\"<>]+", re.IGNORECASE)
_HEADER_RE = re.compile(
    r"(?i)\b(set-cookie|cookie|authorization)\b(['\"]?\s*[:=]\s*)[^\r\n]+"
)


def _redact_url(match: re.Match) -> str:
    url = match.group(0)
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        netloc = parts.netloc.rsplit("@", 1)[-1]  # drop user:password@
        path = parts.path
        if any(host == h or host.endswith("." + h) for h in _SENSITIVE_PATH_HOSTS):
            return f"{parts.scheme}://{netloc}/[redacted]"
        pairs = parse_qsl(parts.query, keep_blank_values=True)
        query = urlencode(
            [(k, v if k in _SAFE_QUERY_KEYS else "REDACTED") for k, v in pairs]
        )
        return urlunsplit((parts.scheme, netloc, path, query, ""))
    except ValueError:
        return "[unreadable URL removed]"


def redact(text: str) -> str:
    """Remove common secrets. A safety net, not a guarantee."""
    text = _HEADER_RE.sub(r"\1\2[redacted]", text)
    text = _URL_RE.sub(_redact_url, text)
    home = str(Path.home())
    if len(home) > 3:
        # Paths in tracebacks would otherwise reveal the Windows user name.
        for variant in (home, home.replace("\\", "/"), home.replace("\\", "\\\\")):
            text = re.sub(re.escape(variant), "~", text, flags=re.IGNORECASE)
    return text


class RedactingFormatter(logging.Formatter):
    """Redacts the final text, so exception tracebacks are covered too."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def setup_logging(logs_dir: Path) -> Path:
    """Configure the "app" logger and return the log file path. Safe to repeat."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / LOG_FILE_NAME

    logger = logging.getLogger("app")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    for old in list(logger.handlers):
        logger.removeHandler(old)
        old.close()

    handler = RotatingFileHandler(
        log_file, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    handler.setFormatter(
        RedactingFormatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    )
    handler.setLevel(logging.INFO)            # details only when asked for
    logger.addHandler(handler)
    return log_file


def set_detailed_logging(on: bool) -> None:
    """Detailed: also write the debug lines (commands and yt-dlp's own output,
    with links and personal details removed). Otherwise Info and above."""
    for handler in logging.getLogger("app").handlers:
        handler.setLevel(logging.DEBUG if on else logging.INFO)
