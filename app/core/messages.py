"""What to tell the user about a failure: one short line, and more on request."""

from app.core.models import ConnectionMode
from app.i18n import t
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
    short = t(kind.value)
    more = []
    if kind is ErrorKind.CANT_RESUME:
        more.append(t(_CANT_RESUME))
    elif kind is ErrorKind.RATE_LIMITED:
        more.append(t(_RATE_LIMITED))
    elif kind is ErrorKind.FILE_PROBLEM and detail:
        short += " " + detail
    if (kind in (ErrorKind.SIGN_IN_REQUIRED, ErrorKind.NETWORK)
            and connection is ConnectionMode.SYSTEM_PROXY):
        more.append(t(_VPN_HINT))
    if kind is not ErrorKind.FILE_EXISTS:
        more.append(t("Details are in the log file. Error type: {}.").format(kind.name))
    return short, "\n\n".join(more)


def ago_text(seconds: float | None) -> str:
    """How long ago an error happened (None: in an earlier session)."""
    if seconds is None:
        return t("Error from an earlier session")
    minutes = int(seconds // 60)
    if minutes < 1:
        return t("Error less than a minute ago")
    if minutes < 120:
        return t("Error {} min ago").format(minutes)
    return t("Error {} h ago").format(minutes // 60)


def hold_text(kind: ErrorKind, site: str) -> tuple[str, str]:
    """The warning bar for downloads that are on hold: (short, details)."""
    retry = "\n\n" + t(
        "Retry now tries one download. If it works, the queue "
        "continues. Nothing else changes your connection or contacts the "
        "website.")
    if kind is ErrorKind.RATE_LIMITED:
        return (
            t("{} is limiting requests. Its waiting downloads are on hold."
              ).format(site),
            t("The app doesn't retry by itself. Waiting at least an hour before "
              "trying again is a cautious choice; it doesn't guarantee that the "
              "website will accept requests then. Retry now asks you to confirm "
              "if it hasn't been an hour.") + retry)
    if kind is ErrorKind.SIGN_IN_REQUIRED:
        return (
            t("{} asks for signing in or a verification check. Its waiting "
              "downloads are on hold.").format(site),
            t("Retrying again and again is unlikely to help. You can wait, or "
              "try another connection in the download's Details. Direct may "
              "expose your own IP address, so use it only if that is safe for "
              "you.") + retry)
    if kind is ErrorKind.UNKNOWN:
        return (
            t("Two downloads from {} in a row failed with errors the app "
              "doesn't recognise. Its waiting downloads are on hold."
              ).format(site),
            t("Something may be wrong with this website or the app. Details are "
              "in the log file.") + retry)
    if kind in (ErrorKind.TOOL_MISSING, ErrorKind.TOOL_PROBLEM,
                ErrorKind.FILE_PROBLEM):
        return (
            t("A tool or the download folder has a problem. Waiting downloads "
              "are on hold."),
            t("Fix the problem first (a missing tool, disk space, or folder "
              "permissions), then use Retry now. Details are in the log file.")
            + retry)
    return (
        t("A network or server problem is holding the queue. Waiting downloads "
          "are on hold."),
        t("Waiting a few minutes before trying again is usually best. Before "
          "you retry, check that your VPN or proxy is as you expect: if it "
          "dropped, a retry may show your own IP address.") + retry)
