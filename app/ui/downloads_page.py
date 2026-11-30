"""The Downloads page: the app's home screen, with every download in a table."""

import logging
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QFile, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core.filenames import sanitize_filename
from app.core.manager import NOT_RESUMABLE
from app.core.models import ConnectionMode, RecordState
from app.core.table_view import Action, Bar, Row, build_row, record_error
from app.engine.errors import ErrorKind
from app.ui.dialogs import ChoiceDialog, DetailsDialog
from app.ui.downloads_controller import DownloadsController
from app.ui.icons import icon
from app.ui.theme import DARK
from app.ui.widgets.common import plain_label

log = logging.getLogger(__name__)

_FIRST, _SECOND, _NAME, _STATUS, _PERCENT, _SIZE, _SPEED, _TIME = range(8)
_WIDTHS = {_FIRST: 40, _SECOND: 40, _STATUS: 160, _PERCENT: 54, _SIZE: 150,
           _SPEED: 90, _TIME: 106}
_STEPS = 1000
_ICON_NAMES = {
    Action.CANCEL: "cancel", Action.DELETE: "delete", Action.PAUSE: "pause",
    Action.RESUME: "resume", Action.RETRY: "retry", Action.FOLDER: "folder",
}


def _icon_button(name: str = "") -> QToolButton:
    button = QToolButton()
    button.setObjectName("rowButton")
    button.setIconSize(QSize(20, 20))
    button.setAutoRaise(True)
    if name:
        button.setIcon(icon(name))
    return button


def _centered(*widgets) -> QWidget:
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(2, 0, 2, 0)
    for widget in widgets:
        layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignCenter)
    return holder


class _RowWidgets:
    """The widgets of one table row, updated in place so that focus and hover
    survive progress updates."""

    def __init__(self, page: "DownloadsPage", table: QTableWidget,
                 index: int, record_id: int) -> None:
        self.first_action: Action | None = None
        self.second_action: Action | None = None
        self.first = _icon_button()
        self.second = _icon_button()
        self.first.clicked.connect(
            lambda _checked=False: page.perform(record_id, self.first_action))
        self.second.clicked.connect(
            lambda _checked=False: page.perform(record_id, self.second_action))
        table.setCellWidget(index, _FIRST, _centered(self.first))
        table.setCellWidget(index, _SECOND, _centered(self.second))

        status = QWidget()
        layout = QVBoxLayout(status)
        layout.setContentsMargins(6, 3, 6, 3)
        layout.setSpacing(2)
        self.status = QLabel()
        self.error = QPushButton(page.tr("Error"))
        self.error.setObjectName("errorLink")
        self.error.setCursor(Qt.CursorShape.PointingHandCursor)
        self.error.clicked.connect(
            lambda _checked=False: page.perform(record_id, Action.RETRY))
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.grey: bool | None = None
        layout.addStretch(1)
        layout.addWidget(self.status)
        layout.addWidget(self.error, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.bar)
        layout.addStretch(1)
        table.setCellWidget(index, _STATUS, status)

        self.percent = QLabel()
        self.open = _icon_button("open")
        self.open.setToolTip(page.tr("Open file"))
        self.open.setAccessibleName(page.tr("Open file"))
        self.open.clicked.connect(lambda _checked=False: page.open_file(record_id))
        table.setCellWidget(index, _PERCENT, _centered(self.percent, self.open))

        self.items = {}
        for column in (_NAME, _SIZE, _SPEED, _TIME):
            item = QTableWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, record_id)
            table.setItem(index, column, item)
            self.items[column] = item

    def show(self, row: Row) -> None:
        for button, old, new in ((self.first, self.first_action, row.first),
                                 (self.second, self.second_action, row.second)):
            if old is not new:
                button.setIcon(icon(_ICON_NAMES[new]))
                button.setAccessibleName(new.value)
        self.first_action, self.second_action = row.first, row.second
        self.first.setToolTip(row.first.value)
        self.second.setToolTip(row.second.value + row.second_hint)
        self.second.setEnabled(row.second_enabled)

        self.status.setText(row.status)
        self.status.setVisible(bool(row.status) and not row.is_error)
        self.error.setVisible(row.is_error)
        self.bar.setVisible(row.bar is not Bar.NONE)
        if row.bar is Bar.BUSY:
            if self.bar.maximum() != 0:
                self.bar.setRange(0, 0)
        else:
            self.bar.setRange(0, _STEPS)
            self.bar.setValue(int(row.bar_percent * _STEPS / 100))
        grey = row.bar is Bar.PAUSED
        if grey is not self.grey:
            self.grey = grey
            color = DARK["paused"] if grey else DARK["accent"]
            self.bar.setStyleSheet(
                f"QProgressBar::chunk {{ background: {color}; }}")

        finished = row.can_open is not None
        self.percent.setText(row.percent)
        self.percent.setVisible(not finished)
        self.open.setVisible(finished)
        self.open.setEnabled(bool(row.can_open))

        name = self.items[_NAME]
        name.setText(row.name)
        name.setIcon(icon(row.badge))
        name.setToolTip(f"{row.website}\n{row.name}\nClick for details")
        self.items[_SIZE].setText(row.size)
        self.items[_SPEED].setText(row.speed)
        self.items[_TIME].setText(row.time)


class DownloadsPage(QWidget):
    new_requested = Signal()

    def __init__(self, controller: DownloadsController) -> None:
        super().__init__()
        self._controller = controller
        self._manager = controller.manager
        self._rows: dict[int, _RowWidgets] = {}
        self._order: list[int] = []
        self._missing: set[int] = set()
        self._popup_open = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(12)
        top = QHBoxLayout()
        heading = QLabel(self.tr("Downloads"))
        heading.setObjectName("pageTitle")
        top.addWidget(heading)
        top.addStretch(1)
        self.clear_button = QPushButton(self.tr("Clear history"))
        self.clear_button.setObjectName("quiet")
        self.clear_button.clicked.connect(lambda _checked=False: self.clear_history())
        top.addWidget(self.clear_button)
        self.new_button = QPushButton(self.tr("New download"))
        self.new_button.setObjectName("primary")
        self.new_button.clicked.connect(lambda _checked=False: self.new_requested.emit())
        top.addWidget(self.new_button)
        layout.addLayout(top)

        self.reason = plain_label("muted")
        self.reason.setText(self.tr(
            "Finish or cancel the current download to start another."))
        layout.addWidget(self.reason)
        self.message = plain_label("warning")
        layout.addWidget(self.message)
        self.empty = plain_label("muted")
        self.empty.setText(self.tr(
            "No downloads yet. Click New download to start."))
        layout.addWidget(self.empty)

        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ["", "", self.tr("Name"), self.tr("Status"), "", self.tr("Size"),
             self.tr("Speed"), self.tr("Time")])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(_NAME, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(36)
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for column, width in _WIDTHS.items():
            self.table.setColumnWidth(column, width)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setIconSize(QSize(20, 20))
        self.table.cellClicked.connect(self._on_cell)
        self.table.cellActivated.connect(self._on_cell)  # Enter key
        layout.addWidget(self.table, 1)
        self._stretch = QWidget()
        layout.addWidget(self._stretch, 1)

        controller.changed.connect(self.refresh)
        controller.message.connect(self.show_message)
        self.show_message("")
        self.check_files()

    # ----- showing -----

    def show_message(self, text: str) -> None:
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def check_files(self) -> None:
        """Look on this PC for moved or deleted files, then redraw."""
        self._missing = {r.id for r in self._manager.records
                         if self._manager.file_missing(r)}
        self.refresh()

    def refresh(self) -> None:
        records = self._manager.records
        order = [r.id for r in records]
        if order != self._order:
            self._order = order
            self.table.setRowCount(0)
            self.table.setRowCount(len(order))
            self._rows = {
                record_id: _RowWidgets(self, self.table, index, record_id)
                for index, record_id in enumerate(order)}
        for record in records:
            self._rows[record.id].show(build_row(
                record, self._manager, record.id in self._missing))
        self.empty.setVisible(not records)
        self.table.setVisible(bool(records))
        self._stretch.setVisible(not records)
        self.clear_button.setVisible(self._manager.has_finished)
        self.new_button.setEnabled(self._manager.can_add)
        self.reason.setVisible(not self._manager.can_add)

    # ----- actions -----

    def _on_cell(self, row: int, column: int) -> None:
        item = self.table.item(row, _NAME)
        if column == _NAME and item is not None:
            self.show_details(item.data(Qt.ItemDataRole.UserRole))

    def perform(self, record_id: int, action: Action) -> None:
        """A button in the row was clicked."""
        record = self._manager.get(record_id)
        if record is None or self._popup_open:
            return
        if action is Action.PAUSE:
            self._controller.pause(record_id)
        elif action is Action.RESUME:
            self._controller.resume(record_id)
        elif action is Action.FOLDER:
            self.show_in_folder(record_id)
        elif action is Action.CANCEL:
            self._ask_cancel(record)
        elif action is Action.DELETE:
            self._ask_delete(record)
        elif action is Action.RETRY:
            self._ask_retry(record)

    def _choose(self, title: str, message: str, details: str,
                choices: list[tuple[str, str]]) -> str | None:
        """Show a popup. Returns the chosen key, or None for Close."""
        dialog = ChoiceDialog(self.window(), title, message, details, choices)
        self._popup_open = True
        try:
            with self._controller.question():
                dialog.exec()
        finally:
            self._popup_open = False
        return dialog.choice

    # The download can change while a popup is open (e.g. finish just as the
    # user clicks), so every choice is checked again by the manager.

    def _ask_cancel(self, record) -> None:
        choice = self._choose(
            self.tr("Cancel download"),
            self.tr("Cancel this download and delete its partial files?"), "",
            [("cancel", self.tr("Cancel download"))])
        if choice != "cancel":
            return
        if record.is_unfinished:
            self._controller.cancel(record.id)
        else:
            self.show_message(self.tr(
                "The download had already finished, so nothing was deleted."))

    def _ask_delete(self, record) -> None:
        if self._manager.file_missing(record):
            choices = [("remove", self.tr("Remove from list"))]
            text = self.tr("The file wasn't found. It may have been moved or "
                           "deleted outside the app.")
        else:
            choices = [("remove", self.tr("Remove from list")),
                       ("delete", self.tr("Delete file"))]
            text = self.tr("Remove from list keeps the file. Delete file moves "
                           "it to the Recycle Bin.")
        choice = self._choose(self.tr("Remove download"), text, "", choices)
        if choice == "remove":
            self._manager.remove(record.id)
        elif choice == "delete":
            if not self._manager.delete_file(record.id, move_to_trash):
                self.show_message(self.tr(
                    "The file couldn't be moved to the Recycle Bin, so it was "
                    "kept. Close any program using it, then try again."))
        self.check_files()

    def _ask_retry(self, record) -> None:
        if not record.is_unfinished or record.id == self._manager.active_id:
            return
        if self._manager.retry_waiting(record.id):
            self._ask_countdown(record)
            return
        if record.state is not RecordState.ERROR:
            return
        short, details = record_error(record)
        if record.error_kind == ErrorKind.FILE_EXISTS.name:
            self._ask_existing(record, short)
            return
        choices = []
        if record.error_kind not in NOT_RESUMABLE:
            short += "\n" + self.tr(
                "Retry keeps the saved part. Start again deletes it.")
            if record.request.connection is ConnectionMode.DIRECT:
                short += "\n" + self.tr(
                    "Direct is selected. It may expose your own IP address.")
            choices = [("retry", self.tr("Retry")),
                       ("again", self.tr("Start again"))]
        choice = self._choose(
            self.tr("Download error"), short, details, choices)
        if choice == "retry":
            self._controller.resume(record.id)
        elif choice == "again":
            self._controller.start_again(record.id)

    def _ask_countdown(self, record) -> None:
        short, details = record_error(record)
        text = short + "\n" + self.tr(
            "Automatic retry {} of {} is waiting. The countdown pauses while "
            "this window is open.").format(
                self._manager.retry.number, self._manager.retry.limit)
        if record.request.connection is ConnectionMode.DIRECT:
            text += "\n" + self.tr(
                "Direct is selected. It may expose your own IP address.")
        choice = self._choose(
            self.tr("Automatic retry"), text, details,
            [("now", self.tr("Retry now")), ("stop", self.tr("Stop retrying"))])
        if choice == "now":
            self._controller.retry_now(record.id)
        elif choice == "stop":
            self._controller.stop_retrying(record.id)

    def _ask_existing(self, record, short: str) -> None:
        details = self.tr(
            "If you overwrite it, the old file is replaced only after the new "
            "download succeeds. Overwrite and Rename start the download again.")
        choice = self._choose(
            self.tr("File already exists"), short, details,
            [("rename", self.tr("Rename")), ("overwrite", self.tr("Overwrite"))])
        if choice == "overwrite":
            self._controller.start_again(record.id, overwrite=True)
        elif choice == "rename":
            name = self._ask_name(record.request.name or record.title)
            if name is not None:
                self._controller.start_again(record.id, name=name)

    def _ask_name(self, current: str) -> str | None:
        with self._controller.question():
            text, accepted = QInputDialog.getText(
                self.window(), self.tr("Rename"), self.tr("New file name"),
                text=current)
        if not accepted:
            return None
        name = sanitize_filename(text)
        if not name:
            self.show_message(self.tr("That file name can't be used."))
            return None
        return name

    def clear_history(self) -> None:
        choice = self._choose(
            self.tr("Clear history"),
            self.tr("Remove all finished downloads from the list? Their files "
                    "are kept."), "", [("clear", self.tr("Clear history"))])
        if choice == "clear":
            self._manager.clear_history()
            self.check_files()

    def show_details(self, record_id: int) -> None:
        record = self._manager.get(record_id)
        if record is None or self._popup_open:
            return

        def set_connection(mode) -> bool:
            changed = self._manager.set_connection(record_id, mode)
            self.refresh()
            return changed

        dialog = DetailsDialog(
            self.window(), record,
            self._manager.can_change_connection(record_id), set_connection)
        self._popup_open = True
        try:
            with self._controller.question():
                dialog.exec()
        finally:
            self._popup_open = False

    def open_file(self, record_id: int) -> None:
        record = self._manager.get(record_id)
        if record is None or self._manager.file_missing(record):
            self.check_files()
        elif not QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(record.file_path))):
            self.show_message(self.tr("Windows couldn't open the file."))

    def show_in_folder(self, record_id: int) -> None:
        record = self._manager.get(record_id)
        if record is None or record.file_path is None:
            return
        reveal(record.file_path)
        self.check_files()


def reveal(path: Path) -> None:
    """Open the file's folder, with the file selected on Windows."""
    if sys.platform == "win32" and path.is_file():
        try:
            # Windows file names can't contain quotes, and no shell is involved.
            subprocess.Popen(f'explorer /select,"{path}"')
            return
        except OSError:
            log.warning("Explorer couldn't be started", exc_info=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


def move_to_trash(path: Path) -> None:
    """Never deletes permanently. The caller checks that the file is gone."""
    if path.is_file():
        QFile.moveToTrash(str(path))
