"""Developer command line for testing the engine before the UI exists.

Run from the project root: python -m app.cli info "<video link>"
"""

import argparse
import logging
import sys

from app.core.models import ConnectionMode
from app.engine.errors import EngineError
from app.engine.ytdlp import YtDlpEngine
from app.infra.logging_setup import setup_logging
from app.infra.paths import LOGS_DIR, TOOLS_DIR


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    info_parser = commands.add_parser("info", help="show a video's details")
    info_parser.add_argument("url")
    info_parser.add_argument(
        "--direct", action="store_true",
        help="skip the system proxy (may expose your own IP address)")
    args = parser.parse_args(argv)

    # Don't crash if the console can't display a character in a title.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    log_file = setup_logging(LOGS_DIR)
    connection = ConnectionMode.DIRECT if args.direct else ConnectionMode.SYSTEM_PROXY
    print(f"Connection: {connection.value}")
    if args.direct:
        print("Note: sites and your internet provider may see your own IP address.")
    try:
        info = YtDlpEngine(TOOLS_DIR).get_video_info(args.url, connection)
    except EngineError as exc:
        # Also records failures that happen before yt-dlp runs.
        logging.getLogger("app.cli").error("Failed: %s %s", exc.kind.name, exc.detail)
        print(f"Error [{exc.kind.name}]: {exc.user_message}")
        if exc.detail:
            print(f"Detail: {exc.detail}")
        print(f"Log file: {log_file}")
        return 1
    except Exception:
        logging.getLogger("app.cli").exception("Unexpected error")
        print(f"Unexpected error. See the log file: {log_file}")
        return 2

    print(f"Title:     {info.title}")
    print(f"Uploader:  {info.uploader or 'unknown'}")
    print(f"Website:   {info.website}")
    if info.duration_seconds is not None:
        minutes, seconds = divmod(int(info.duration_seconds), 60)
        print(f"Duration:  {minutes}:{seconds:02d}")
    qualities = ", ".join(f"{q}p" for q in info.video_qualities)
    print(f"Qualities: {qualities or 'none reported'}")
    print(f"Audio:     {'yes' if info.has_audio else 'none reported'}")
    print(f"Formats:   {len(info.formats)}")
    print(f"Log file:  {log_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
