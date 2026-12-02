"""A local test server that can pretend to fail. For testing on this PC only.

It serves a folder at http://127.0.0.1:8000/. While a file named fail.txt in that
folder contains 429, 502, 503 or 504, every request gets that error instead.
Delete the file to serve normally again.

    python scripts/flaky_server.py <folder>

Add --rate 200 to serve about 200 KB per second, so a download lasts long enough
to pause, queue and cancel.
"""

import argparse
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CONTROL_FILE = "fail.txt"
ERRORS = (429, 502, 503, 504)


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
    args = parser.parse_args()
    if not args.folder.is_dir():
        parser.error(f"No such folder: {args.folder}")
    with make_server(args.folder, args.port, args.rate) as server:
        print(f"Serving {args.folder} at http://127.0.0.1:{args.port}/")
        print(f"To fail, put one of {ERRORS} in {CONTROL_FILE}. Ctrl+C stops.")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Stopped.")


if __name__ == "__main__":
    main()
