"""A local test server that can pretend to fail. For testing on this PC only.

It serves a folder at http://127.0.0.1:8000/. While a file named fail.txt in that
folder contains 429, 502, 503 or 504, every request gets that error instead.
Delete the file to serve normally again.

    python scripts/flaky_server.py <folder>

Add --rate 200 to serve about 200 KB per second, so a download lasts long enough
to pause, queue and cancel.

Add --playlist to also write playlist.xml in the folder: a small podcast-style
list of every media file there. Paste http://127.0.0.1:8000/playlist.xml into
"Video link" to test playlists without contacting any website.
"""

import argparse
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

CONTROL_FILE = "fail.txt"
ERRORS = (429, 502, 503, 504)
MEDIA = (".mp4", ".webm", ".mkv", ".m3u8", ".mp3", ".ogg", ".opus", ".m4a")
PLAYLIST_FILE = "playlist.xml"


class FlakyHandler(SimpleHTTPRequestHandler):
    def _forced_error(self) -> int | None:
        try:
            text = (Path(self.directory) / CONTROL_FILE).read_text("utf-8-sig")
            code = int(text.strip())
        except (OSError, ValueError):
            return None
        return code if code in ERRORS else None

    def send_head(self):  # used for both GET and HEAD requests
        code = self._forced_error()
        if code is None:
            return super().send_head()
        self.send_error(code)
        return None


class SlowHandler(FlakyHandler):
    rate = 0  # bytes per second; 0 means no limit

    def copyfile(self, source, outputfile):
        if not self.rate:
            return super().copyfile(source, outputfile)
        chunk = max(1, self.rate // 10)
        while data := source.read(chunk):
            outputfile.write(data)
            time.sleep(0.1)


def write_playlist(folder: Path, port: int) -> int:
    """Write playlist.xml listing the media files in the folder; return how many."""
    files = sorted(f for f in folder.iterdir()
                   if f.is_file() and f.suffix.lower() in MEDIA)
    items = "".join(
        f"<item><title>{escape(f.stem)}</title>"
        f'<enclosure url="http://127.0.0.1:{port}/{quote(f.name)}"/>'
        f"<guid>{escape(f.name)}</guid></item>"
        for f in files)
    (folder / PLAYLIST_FILE).write_text(
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        f"<title>Test playlist</title>{items}</channel></rss>", encoding="utf-8")
    return len(files)


def make_server(folder: Path, port: int, rate_kb: int = 0) -> ThreadingHTTPServer:
    # 127.0.0.1: other devices on the network can't reach it.
    handler = type("Handler", (SlowHandler,), {"rate": rate_kb * 1024})
    return ThreadingHTTPServer(
        ("127.0.0.1", port), partial(handler, directory=str(folder)))


def main() -> None:
    parser = argparse.ArgumentParser(description="Local test server")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--rate", type=int, default=0, metavar="KB_PER_SECOND",
                        help="slow every download to about this speed")
    parser.add_argument("--playlist", action="store_true",
                        help=f"write {PLAYLIST_FILE} listing the media files")
    args = parser.parse_args()
    if not args.folder.is_dir():
        parser.error(f"No such folder: {args.folder}")
    if args.playlist:
        count = write_playlist(args.folder, args.port)
        print(f"Wrote {PLAYLIST_FILE} with {count} items: "
              f"http://127.0.0.1:{args.port}/{PLAYLIST_FILE}")
    with make_server(args.folder, args.port, args.rate) as server:
        print(f"Serving {args.folder} at http://127.0.0.1:{args.port}/")
        print(f"To fail, put one of {ERRORS} in {CONTROL_FILE}. Ctrl+C stops.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Stopped.")


if __name__ == "__main__":
    main()
