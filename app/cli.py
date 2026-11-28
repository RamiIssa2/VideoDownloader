"""Developer command line for testing the engine before the UI exists.

Run from the project root:
    python -m app.cli info "<video link>"
    python -m app.cli download "<video link>" [--folder PATH] [--name NAME]
"""

import argparse
import logging
import sys
from pathlib import Path

from app.core.models import ConnectionMode, DownloadRequest, Progress, VideoInfo
from app.engine.errors import EngineError
from app.engine.ytdlp import YtDlpEngine
from app.infra.logging_setup import setup_logging
from app.infra.paths import LOGS_DIR, TOOLS_DIR


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("url")
    shared.add_argument(
        "--direct", action="store_true",
        help="skip the system proxy (may expose your own IP address)")
    commands.add_parser("info", parents=[shared], help="show a video's details")
    download = commands.add_parser(
        "download", parents=[shared], help="download one video")
    download.add_argument(
        "--folder", type=Path, default=Path.home() / "Downloads",
        help="where to save (default: your Downloads folder)")
    download.add_argument("--name", help="file name without extension")
    download.add_argument(
        "--max-quality", type=int, metavar="P",
        help="e.g. 480; default is the best available")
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
    engine = YtDlpEngine(TOOLS_DIR)
    try:
        if args.command == "info":
            print_info(engine.get_video_info(args.url, connection))
        else:
            run_download(engine, args, connection)
    except KeyboardInterrupt:
        logging.getLogger("app.cli").info("Stopped by the user")
        print("\nStopped. Partial files are kept; run the same command to try resuming.")
        return 130
    except EngineError as exc:
        # Also records failures that happen before yt-dlp runs.
        logging.getLogger("app.cli").error("Failed: %s %s", exc.kind.name, exc.detail)
        print(f"\nError [{exc.kind.name}]: {exc.user_message}")
        if exc.detail:
            print(f"Detail: {exc.detail}")
        print(f"Log file: {log_file}")
        return 1
    except Exception:
        logging.getLogger("app.cli").exception("Unexpected error")
        print(f"Unexpected error. See the log file: {log_file}")
        return 2

    print(f"Log file: {log_file}")
    return 0


def print_info(info: VideoInfo) -> None:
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


def format_progress(progress: Progress) -> str:
    percent = progress.percent
    parts = ["  ?%" if percent is None else f"{percent:5.1f}%"]
    if progress.downloaded_bytes is not None:
        parts.append(f"{progress.downloaded_bytes / 1_048_576:.1f} MiB")
    if progress.speed:
        parts.append(f"{progress.speed / 1024:.0f} KiB/s")
    if progress.eta_seconds is not None:
        minutes, seconds = divmod(progress.eta_seconds, 60)
        parts.append(f"ETA {minutes}:{seconds:02d}")
    return "  ".join(parts)


def run_download(engine: YtDlpEngine, args: argparse.Namespace,
                 connection: ConnectionMode) -> None:
    line_open = False

    def show_progress(progress: Progress) -> None:
        nonlocal line_open
        # "\r" rewrites the same line; padding clears leftover characters.
        print(f"\r{format_progress(progress):<70}", end="", flush=True)
        line_open = True

    def show_status(message: str) -> None:
        nonlocal line_open
        if line_open:
            print()
            line_open = False
        print(message, flush=True)

    request = DownloadRequest(args.url, args.folder, args.name,
                              args.max_quality, connection)
    result = engine.download(request, show_progress, show_status)
    if result.already_existed:
        show_status("A file with this name already exists. Nothing was overwritten.")
    else:
        show_status("Done.")
    if result.path:
        print(f"File:     {result.path}")


if __name__ == "__main__":
    sys.exit(main())
