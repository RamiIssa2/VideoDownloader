"""What to tell the user about a failure: one short line, and more on request."""

from app.core.models import ConnectionMode
from app.engine.errors import ErrorKind

_VPN_HINT = (
    "If a VPN is on, turning it off may help. Without it, System proxy may show "
    "your own IP address, so turn it off only if that is safe for you.")
_CANT_RESUME = (
    "The site no longer offers the same video or audio data that this download "
    "started with, or the app has no record of it. Adding to the saved part could "
    "damage the file.\n\n"
    "You can try another connection in Details, then click Retry. The saved part "
    "is kept until you choose Start again or cancel; both delete it.")
_RATE_LIMITED = (
    "The app stops the download at once and doesn't retry by itself. Waiting at "
    "least an hour before trying again is a cautious choice. It doesn't guarantee "
    "that the website will accept requests then.")


def error_text(
    kind: ErrorKind, detail: str, connection: ConnectionMode
) -> tuple[str, str]:
    """(short message, extra details)."""
    short = kind.value
    more = []
    if kind is ErrorKind.CANT_RESUME:
        more.append(_CANT_RESUME)
    elif kind is ErrorKind.RATE_LIMITED:
        more.append(_RATE_LIMITED)
    elif kind is ErrorKind.FILE_PROBLEM and detail:
        short += " " + detail
    if (kind in (ErrorKind.SIGN_IN_REQUIRED, ErrorKind.NETWORK)
            and connection is ConnectionMode.SYSTEM_PROXY):
        more.append(_VPN_HINT)
    if kind is not ErrorKind.FILE_EXISTS:
        more.append(f"Details are in the log file. Error type: {kind.name}.")
    return short, "\n\n".join(more)
