"""Checks for and downloads a newer version of the app in a background thread;
results come back by signals on the UI thread."""

import threading

from PySide6.QtCore import QObject, Signal

from app.core.models import ConnectionMode
from app.infra import appupdate, toolsetup
from app.infra.paths import user_data_dir


class AppUpdateWorker(QObject):
    checked = Signal(object)          # a Release
    check_failed = Signal(str)
    progress = Signal(object, object)  # bytes done, total (0 = unknown)
    downloaded = Signal(str)          # path of the checked installer
    failed = Signal(str)              # a message that is safe to show
    stopped = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.busy = False
        self._stop = threading.Event()

    @staticmethod
    def folder():
        return user_data_dir() / "updates"

    def check(self, connection: ConnectionMode) -> None:
        if self.busy:
            return
        self.busy = True

        def work() -> None:
            try:
                self.checked.emit(appupdate.fetch_latest_release(connection))
            except appupdate.AppUpdateError as error:
                self.check_failed.emit(str(error))
            except Exception:
                self.check_failed.emit("The check didn't work. Try again later.")
            finally:
                self.busy = False

        threading.Thread(target=work, daemon=True).start()

    def download(self, release, connection: ConnectionMode) -> None:
        if self.busy:
            return
        self.busy = True
        self._stop = threading.Event()
        stop = self._stop

        def work() -> None:
            try:
                path = appupdate.download_setup(
                    release, self.folder(), connection,
                    lambda d, t: self.progress.emit(d, t), stop)
                self.busy = False
                self.downloaded.emit(str(path))
            except toolsetup.Cancelled:
                self.busy = False
                self.stopped.emit()
            except appupdate.AppUpdateError as error:
                self.busy = False
                self.failed.emit(str(error))
            except Exception:
                appupdate.log.exception("The update download failed")
                self.busy = False
                self.failed.emit("Something went wrong. Try again.")

        threading.Thread(target=work, daemon=True).start()

    def cancel(self) -> None:
        self._stop.set()
