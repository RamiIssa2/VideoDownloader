"""Gets the tools in a background thread; progress and the result come back by
signals on the UI thread."""

import threading

from PySide6.QtCore import QObject, Signal

from app.core.models import ConnectionMode
from app.infra import toolsetup, toolupdate


class ToolsWorker(QObject):
    progress = Signal(str, object, object)   # component, bytes done, total (-1: installing)
    finished = Signal(bool, str)             # ok, a message that is safe to show

    def __init__(self, tools_dir) -> None:
        super().__init__()
        self._tools = tools_dir
        self._stop = threading.Event()
        self.busy = False

    def start(self, components, connection: ConnectionMode,
              update: bool = False) -> None:
        """update=True: Update tools (the old ffmpeg/deno are saved first)."""
        if self.busy:
            return
        self.busy = True
        self._stop = threading.Event()
        stop = self._stop

        def work() -> None:
            try:
                run = toolupdate.update_tools if update else toolsetup.get_tools
                result = run(
                    components, self._tools, connection,
                    lambda c, d, t: self.progress.emit(c, d, t), stop)
            except Exception:                       # never leave the screen hanging
                toolsetup.log.exception("Getting the tools failed")
                result = toolsetup.SetupResult(False, "Something went wrong. Try again.")
            self.busy = False
            self.finished.emit(result.ok, result.message)

        threading.Thread(target=work, daemon=True).start()

    def cancel(self) -> None:
        self._stop.set()
