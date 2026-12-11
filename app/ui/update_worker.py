"""Runs the slow update jobs in a background thread; results come back by
signals on the UI thread."""

import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

from app.core.models import ConnectionMode
from app.infra import toolsetup, updates


class UpdateWorker(QObject):
    versions = Signal(object)         # {"yt-dlp": "...", "ffmpeg": ..., "deno": ...}
    checked = Signal(str)             # the newest version
    check_failed = Signal(str)        # a message that is safe to show
    finished = Signal(bool, str)      # ok, message (update or restore)
    tools_checked = Signal(object)    # {component: ok / missing / damaged}

    def __init__(self, tools_dir) -> None:
        super().__init__()
        self._tools = tools_dir
        self.busy = False

    def _run(self, job: Callable[[], None]) -> bool:
        if self.busy:
            return False
        self.busy = True

        def work() -> None:
            try:
                job()
            finally:
                self.busy = False

        threading.Thread(target=work, daemon=True).start()
        return True

    def read_versions(self) -> None:
        self._run(lambda: self.versions.emit(updates.tool_versions(self._tools)))

    def check(self, connection: ConnectionMode) -> None:
        def job() -> None:
            try:
                self.checked.emit(updates.fetch_latest(connection))
            except updates.UpdateError as error:
                self.check_failed.emit(str(error))
        self._run(job)

    def update(self, tag: str, connection: ConnectionMode) -> None:
        def job() -> None:
            r = updates.update_ytdlp(self._tools, tag, connection)
            self.finished.emit(r.ok, r.message)
        self._run(job)

    def restore(self) -> None:
        def job() -> None:
            r = updates.restore_backup(self._tools)
            self.finished.emit(r.ok, r.message)
        self._run(job)

    def check_tools(self) -> None:
        """The thorough check: reads every tool file and compares its hash."""
        self._run(lambda: self.tools_checked.emit(
            toolsetup.check_tools(self._tools, deep=True)))
