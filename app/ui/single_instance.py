"""Only one copy of the app runs at a time (two would share the same history
and settings files). A second start asks the first one to show its window and
then quits."""

import getpass
import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from app.infra.paths import FROZEN

log = logging.getLogger(__name__)


def server_name() -> str:
    """Per Windows user; the code run from source has its own, so working on
    the app does not fight with the installed one."""
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return f"VideoDownloader-{user}" + ("" if FROZEN else "-dev")


def ask_running_copy_to_show(name: str | None = None) -> bool:
    """True if another copy is running (it was asked to show its window)."""
    socket = QLocalSocket()
    socket.connectToServer(name or server_name())
    if not socket.waitForConnected(500):
        return False
    socket.write(b"show")
    socket.flush()
    socket.waitForBytesWritten(500)
    socket.disconnectFromServer()
    return True


class InstanceListener(QObject):
    """Listens for a second start; `show_requested` fires for each one."""

    show_requested = Signal()

    def __init__(self, name: str | None = None) -> None:
        super().__init__()
        self._server = QLocalServer(self)
        name = name or server_name()
        QLocalServer.removeServer(name)        # a leftover of a crashed copy
        if not self._server.listen(name):
            log.warning("Could not listen for a second start: %s",
                        self._server.errorString())
        self._server.newConnection.connect(self._on_connection)

    def close(self) -> None:
        self._server.close()

    def _on_connection(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            socket.waitForReadyRead(200)
            socket.readAll()
            socket.disconnectFromServer()
            socket.deleteLater()
            self.show_requested.emit()
