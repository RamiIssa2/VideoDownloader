"""Turn yt-dlp's error text into a category and a readable message."""

from enum import Enum


class ErrorKind(Enum):
    INVALID_URL = "The link isn't a valid web address."
    UNSUPPORTED_SITE = "This website or link isn't supported."
    NETWORK = "Network problem. Check your connection and try again."
    TIMEOUT = "The request took too long and was stopped."
    RATE_LIMITED = "The website is limiting requests. Wait a while and try again."
    SERVER_UNAVAILABLE = "The server or proxy is temporarily unavailable."
    SIGN_IN_REQUIRED = "The website requires signing in or a verification check."
    UNAVAILABLE = "This video isn't available."
    # Problems of one video only: they never stop the queue (see the manager).
    AGE_RESTRICTED = ("Age-restricted: YouTube asks for a sign-in, and this app "
                      "doesn't use account cookies.")
    PRIVATE = "This video is private. Only its owner can watch it."
    MEMBERS_ONLY = "This video is only for the channel's members."
    PRIVATE_PLAYLIST = ("This playlist is private. In YouTube, set it to "
                        "Unlisted (anyone with the link can open it), then try "
                        "again.")
    FORMAT_UNAVAILABLE = ("That type or quality isn't available now. Cancel, then "
                          "get the details again.")
    CANT_RESUME = ("This download can't be resumed. It needs to start again from "
                   "the beginning.")
    CANT_CONVERT = ("This video can't be saved in that format. Choose Original "
                    "(or MKV for video).")
    DRM = "This content is copy-protected (DRM) and can't be downloaded."
    PLAYLIST = "This is a playlist link."
    FILE_EXISTS = "A file with this name already exists. Nothing was changed."
    TOOL_MISSING = "A required tool is missing from the tools folder."
    TOOL_PROBLEM = "A download tool failed to run correctly."
    FILE_PROBLEM = "Couldn't save the file. Check the folder, permissions and disk space."
    UNKNOWN = "Something went wrong. See the log for details."


class EngineError(Exception):
    """An expected failure, with a category the UI can act on."""

    def __init__(self, kind: ErrorKind, detail: str = "", playlist=None) -> None:
        super().__init__(detail or kind.value)
        self.kind = kind
        self.detail = detail
        self.playlist = playlist  # for PLAYLIST: the list the link points to

    @property
    def user_message(self) -> str:
        return self.kind.value


# Checked in order: specific causes come before general network wording.
# These match human-readable text, which can change between yt-dlp versions.
_PATTERNS: tuple[tuple[ErrorKind, tuple[str, ...]], ...] = (
    (ErrorKind.DRM, ("drm protect", "drm-protect")),
    (ErrorKind.CANT_CONVERT, ("not currently supported in container",
                              "could not write header", "remuxing failed",
                              "postprocessing: conversion failed",
                              "unable to remux")),
    (ErrorKind.FILE_PROBLEM, ("no space left", "permission denied", "access is denied",
                              "unable to open for writing", "unable to rename",
                              "unable to create directory")),
    (ErrorKind.UNSUPPORTED_SITE, ("unsupported url",)),
    (ErrorKind.RATE_LIMITED, ("http error 429", "too many requests", "rate-limit")),
    # One video's problems come before the website-wide "sign in" check.
    (ErrorKind.AGE_RESTRICTED, ("confirm your age", "age-restricted",
                                "inappropriate for some users")),
    (ErrorKind.PRIVATE_PLAYLIST, ("playlist is private", "playlist does not exist",
                                  "this playlist type is unviewable")),
    (ErrorKind.PRIVATE, ("private video",)),
    (ErrorKind.MEMBERS_ONLY, ("members-only", "members only", "join this channel")),
    (ErrorKind.SIGN_IN_REQUIRED, ("sign in to", "login required")),
    (ErrorKind.FORMAT_UNAVAILABLE, ("requested format is not available",)),
    (ErrorKind.UNAVAILABLE, ("video unavailable", "has been removed",
                             "not available", "http error 404")),
    (ErrorKind.SERVER_UNAVAILABLE, ("http error 502", "http error 503",
                                    "http error 504")),
    (ErrorKind.NETWORK, ("getaddrinfo failed", "failed to resolve", "timed out",
                         "connection reset", "connection refused",
                         "connection aborted", "network is unreachable",
                         "transporterror", "unable to connect",
                         "remote end closed connection", "ssl:",
                         "more expected",
                         # Windows' wording for lost or refused connections
                         "actively refused", "unreachable", "forcibly closed",
                         "failed to establish a new connection")),
)


# Causes trusted from retry messages when a fragment is reported missing.
_FRAGMENT_CAUSES = (ErrorKind.RATE_LIMITED, ErrorKind.SERVER_UNAVAILABLE,
                    ErrorKind.NETWORK, ErrorKind.TIMEOUT)


def classify_download(errors: str, output: str) -> ErrorKind:
    """Classify a failed download from its error lines and recent output."""
    kind = classify(errors or output)
    if kind is ErrorKind.UNKNOWN and "unable to continue" in errors.lower():
        # A missing fragment: the cause is only in the earlier retry messages.
        causes = "\n".join(s for s in output.splitlines() if "Got error:" in s)
        cause = classify(causes)
        if cause in _FRAGMENT_CAUSES:
            return cause
    return kind


def classify(error_text: str) -> ErrorKind:
    lowered = error_text.lower()
    for kind, needles in _PATTERNS:
        if any(needle in lowered for needle in needles):
            return kind
    return ErrorKind.UNKNOWN
