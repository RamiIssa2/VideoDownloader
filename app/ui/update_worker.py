"""Runs the slow update jobs in a background thread; results come back by
signals on the UI thread."""

import logging
import threading
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal

from app.core.models import ConnectionMode
from app.infra import toolsetup, toolupdate, updates


log = logging.getLogger(__name__)


class UpdateWorker(QObject):
    versions = Signal(object)         # {"yt-dlp": "...", "ffmpeg": ..., "deno": ...}
    checked = Signal(str)             # the newest version
    check_failed = Signal(str)        # a message that is safe to show
    finished = Signal(bool, str)      # ok, message (update or restore)
    tools_checked = Signal(object)    # {component: ok / missing / damaged}
    tools_report = Signal(object)     # a ToolsReport, after the check found no damage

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
        self._run(lambda: self.versions.emit(toolupdate.installed_versions(self._tools)))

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

    def check_tools(self, connection: ConnectionMode) -> None:
        """The thorough check: reads every tool file and compares its hash.
        If nothing is damaged, it also looks up the newest ffmpeg and deno."""
        def job() -> None:
            status = toolsetup.check_tools(self._tools, deep=True)
            self.tools_checked.emit(status)
            if toolsetup.problems(status):
                return
            try:
                report = toolupdate.check_for_updates(
                    self._tools, toolsetup.make_opener(connection))
            except Exception:       # never leave the bar running
                log.warning("The tools check failed", exc_info=True)
                report = toolupdate.ToolsReport(
                    installed=toolupdate.installed_versions(self._tools),
                    lookup_failed=True)
            self.tools_report.emit(report)
        self._run(job)

    def restore_tools(self) -> None:
        def job() -> None:
            r = toolupdate.restore_tools(self._tools)
            self.finished.emit(r.ok, r.message)
        self._run(job)
