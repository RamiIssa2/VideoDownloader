"""The Downloads page: the app's home screen, with every download in a table."""

import logging
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QFile, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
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

from app.i18n import t
from app.core.filenames import sanitize_filename
from app.core.filters import RecordFilter, options
from app.core.groups import Entry, build_entries, cancel_order, summarize
from app.core.manager import NOT_RESUMABLE
from app.core.models import ConnectionMode, RecordState
from app.core.messages import ago_text, hold_text
from app.core.table_view import Action, Bar, Row, build_row, record_error
from app.engine.errors import ErrorKind
from app.ui.dialogs import ChoiceDialog, DetailsDialog
from app.ui.downloads_controller import DownloadsController
from app.ui.icons import icon
from app.ui.theme import COLORS, notifier
from app.core.formatting import format_size
from app.ui.widgets.common import plain_label
from app.ui.widgets.filter_bar import FilterBar
from app.ui.widgets.floating import FloatingPanel
from app.ui.widgets.group_header import GroupHeader
from app.ui.widgets.group_paint import LINE_WIDTH, GroupPainted
from app.ui.widgets.group_table import GroupTable
from app.ui.widgets.name_cell import NameCell
from app.ui.widgets.short_warning import ShortWarning

log = logging.getLogger(__name__)

_FIRST, _SECOND, _NAME, _STATUS, _PERCENT, _SIZE, _SPEED, _TIME = range(8)
_WIDTHS = {_FIRST: 40, _SECOND: 40, _STATUS: 160, _PERCENT: 54, _SIZE: 150,
           _SPEED: 90, _TIME: 106}
_STEPS = 1000
_ICON_NAMES = {
    Action.CANCEL: "cancel", Action.DELETE: "delete", Action.PAUSE: "pause",
    Action.RESUME: "resume", Action.RETRY: "retry", Action.FOLDER: "folder",
    Action.START: "resume",
}


def _icon_button(name: str = "") -> QToolButton:
    button = QToolButton()
    button.setObjectName("rowButton")
    button.setIconSize(QSize(20, 20))
    button.setAutoRaise(True)
    if name:
        button.setIcon(icon(name))
    return button


def _centered(*widgets) -> GroupPainted:
    holder = GroupPainted()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(2, 0, 2, 0)
    for widget in widgets:
        layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignCenter)
    return holder


class _RowWidgets:
    """The widgets of one table row, updated in place so that focus and hover
    survive progress updates."""

    def __init__(self, page: "DownloadsPage", table: QTableWidget,
                 index: int, record_id: int, grouped: bool = False) -> None:
        self.first_action: Action | None = None
        self.second_action: Action | None = None
        self.first = _icon_button()
        self.second = _icon_button()
        self.first.clicked.connect(
            lambda _checked=False: page.perform(record_id, self.first_action))
        self.second.clicked.connect(
            lambda _checked=False: page.perform(record_id, self.second_action))
        first_cell = _centered(self.first)
        second_cell = _centered(self.second)
        table.setCellWidget(index, _FIRST, first_cell)
        table.setCellWidget(index, _SECOND, second_cell)

        status = GroupPainted()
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
        percent_cell = _centered(self.percent, self.open)
        table.setCellWidget(index, _PERCENT, percent_cell)

        self.name_cell = NameCell(page.tr("Details"))
        self.name_cell.details_requested.connect(
            lambda: page.show_details(record_id))
        table.setCellWidget(index, _NAME, self.name_cell)

        self.items = {}
        for column in (_NAME, _SIZE, _SPEED, _TIME):
            item = QTableWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, record_id)
            table.setItem(index, column, item)
            self.items[column] = item
        if grouped:
            # The videos of a playlist: a light tint, and a blue line down the
            # left edge that joins them to their header.
            tint = COLORS["group_tint"]
            first_cell.set_group(tint, LINE_WIDTH)
            for widget in (second_cell, status, percent_cell, self.name_cell):
                widget.set_group(tint)

    def show(self, row: Row) -> None:
        for button, old, new in ((self.first, self.first_action, row.first),
                                 (self.second, self.second_action, row.second)):
            if old is not new:
                button.setIcon(icon(_ICON_NAMES[new]))
                button.setAccessibleName(t(new.value))
        self.first_action, self.second_action = row.first, row.second
        self.first.setToolTip(t(row.first.value))
        self.second.setToolTip(t(row.second.value) + row.second_hint)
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
            color = COLORS["paused"] if grey else COLORS["accent"]
            self.bar.setStyleSheet(
                f"QProgressBar::chunk {{ background: {color}; }}")

        finished = row.can_open is not None
        self.percent.setText(row.percent)
        self.percent.setVisible(not finished)
        self.open.setVisible(finished)
        self.open.setEnabled(bool(row.can_open))

        tip = f"{row.website}\n{row.name}"
        if row.note:
            tip += f"\n{row.note}"
        self.name_cell.show_row(row.name, row.badge, tip)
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
        self._order: list[tuple] = []             # what each table row is
        self._entries: list[Entry] = []
        self._row_of: dict[int, int] = {}         # record id -> table row
        self._headers: dict[int, tuple[int, GroupHeader]] = {}  # group key -> row
        self._collapsed: set[int] = set(self._manager.folded_groups)  # folded groups
        self._missing: set[int] = set()
        self._popup_open = False
        self._unfinished: set[int] | None = None  # to notice hidden finishes
        self.filter = RecordFilter()  # not remembered when the app closes

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(12)
        top = QHBoxLayout()
        heading = QLabel(self.tr("Downloads"))
        heading.setObjectName("pageTitle")
        top.addWidget(heading)
        top.addStretch(1)
        self.queue_button = QPushButton()
        self.queue_button.setObjectName("quiet")
        self.queue_button.clicked.connect(
            lambda _checked=False: self._toggle_queue())
        top.addWidget(self.queue_button)
        self.clear_button = QPushButton(self.tr("Clear history"))
        self.clear_button.setObjectName("quiet")
        self.clear_button.clicked.connect(lambda _checked=False: self.clear_history())
        top.addWidget(self.clear_button)
        self.new_button = QPushButton(self.tr("New download"))
        self.new_button.setObjectName("primary")
        self.new_button.clicked.connect(lambda _checked=False: self.new_requested.emit())
        top.addWidget(self.new_button)
        layout.addLayout(top)
        self.filter_bar = FilterBar(self.filter)
        self.filter_bar.changed.connect(self.apply_filter)
        self.filter_bar.clear_requested.connect(self.clear_filter)
        layout.addWidget(self.filter_bar)
        QShortcut(QKeySequence.StandardKey.Find, self,
                  activated=self.filter_bar.focus_search)

        # Warnings float over the page, so they never push the table down.
        # One card for each reason that keeps waiting downloads from starting
        # (it stays until solved), and a message that fades by itself.
        self.floating = FloatingPanel(self)
        self.toast = self.floating.toast
        self.toast.changed.connect(self._place_floating)
        self._hold_bars: dict[str, dict] = {}
        self.empty = plain_label("muted")
        self.empty.setText(self.tr(
            "No downloads yet. Click New download to start."))
        layout.addWidget(self.empty)
        self.no_match = QWidget()
        no_match = QVBoxLayout(self.no_match)
        no_match.setContentsMargins(0, 8, 0, 0)
        no_match_text = plain_label("muted")
        no_match_text.setText(self.tr("No downloads match."))
        no_match_clear = QPushButton(self.tr("Clear search and filters"))
        no_match_clear.clicked.connect(lambda _checked=False: self.clear_filter())
        no_match.addWidget(no_match_text)
        no_match.addWidget(no_match_clear, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.no_match)

        self.table = GroupTable(0, 8)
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
        self.total_speed = plain_label("muted")
        self.total_speed.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.total_speed.hide()
        layout.addWidget(self.total_speed)

        controller.changed.connect(self.refresh)
        notifier.changed.connect(self._theme_changed)
        controller.message.connect(self.show_message)
        self.show_message("")
        self.check_files()

    # ----- showing -----

    def _theme_changed(self) -> None:
        """The rows hold colours and icons of the old theme: build them again."""
        self._order = None
        self.refresh()

    def show_message(self, text: str) -> None:
        self.toast.show_text(text)

    def _place_floating(self) -> None:
        # Below the search row, over the top right of the table.
        above = (self.filter_bar if self.filter_bar.isVisible()
                 else self.new_button)
        self.floating.place(self.width(), above.geometry().bottom() + 8)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_floating()

    def check_files(self) -> None:
        """Look on this PC for moved or deleted files, then redraw."""
        self._missing = {r.id for r in self._manager.records
                         if self._manager.file_missing(r)}
        self.refresh()

    def refresh(self) -> None:
        records = self._manager.records
        entries = build_entries(records)
        order = [(e.record_id, e.group.key if e.is_header else None)
                 for e in entries]
        if order != self._order:
            self._rebuild(entries, order)
        for record in records:
            self._rows[record.id].show(build_row(
                record, self._manager, record.id in self._missing))
        self._show_headers()
        self.clear_button.setVisible(self._manager.has_finished)
        self.filter_bar.set_options(
            options(records, self._manager, self._missing))
        self.apply_filter()
        self._show_queue_button()
        self._show_holds()
        self._show_total_speed()

    def _show_total_speed(self) -> None:
        """"2 running · 1.8 MB/s in total": the sum of the speeds."""
        manager = self._manager
        speed = manager.total_speed
        if not manager.running or not speed:
            self.total_speed.hide()
            return
        self.total_speed.setText(self.tr("{} running · {}/s in total").format(
            len(manager.running), format_size(int(speed))))
        self.total_speed.show()

    def _rebuild(self, entries: list[Entry], order: list[tuple]) -> None:
        self._order, self._entries = order, entries
        self.table.clearSpans()
        self.table.setRowCount(0)
        self.table.setRowCount(len(entries))
        self._rows, self._row_of, self._headers = {}, {}, {}
        for index, entry in enumerate(entries):
            if entry.is_header:
                header = GroupHeader(self.tr("Cancel remaining"))
                key = entry.group.key
                header.toggled.connect(lambda key=key: self._toggle_group(key))
                header.cancel_requested.connect(
                    lambda group=entry.group: self._ask_cancel_group(group))
                self.table.setSpan(index, 0, 1, self.table.columnCount())
                self.table.setCellWidget(index, 0, header)
                self.table.setRowHeight(index, 40)
                self._headers[key] = (index, header)
            else:
                self._row_of[entry.record_id] = index
                self._rows[entry.record_id] = _RowWidgets(
                    self, self.table, index, entry.record_id,
                    grouped=entry.group is not None)
        self.table.set_row_tints({
            index: COLORS["group_head"] if entry.is_header else COLORS["group_tint"]
            for index, entry in enumerate(entries) if entry.group is not None})
        # A fold remembered for a group that is gone is forgotten.
        if not self._collapsed <= set(self._headers):
            self._collapsed &= set(self._headers)
            self._manager.save_folded_groups(self._collapsed)

    def _group_records(self, group) -> list:
        records = (self._manager.get(i) for i in group.record_ids)
        return [r for r in records if r is not None]

    def _show_headers(self) -> None:
        for entry in self._entries:
            if not entry.is_header:
                continue
            group = entry.group
            _row, header = self._headers[group.key]
            records = self._group_records(group)
            summary = summarize(records)
            collapsed = group.key in self._collapsed
            header.show_group(
                group.title, summary.text, summary.percent,
                summary.remaining > 0, collapsed,
                self.tr("Show the videos") if collapsed
                else self.tr("Hide the videos"))

    def _toggle_group(self, key: int) -> None:
        if key in self._collapsed:
            self._collapsed.discard(key)
        else:
            self._collapsed.add(key)
        self._manager.save_folded_groups(self._collapsed)
        self._show_headers()
        self.apply_filter()

    def _ask_cancel_group(self, group) -> None:
        records = self._group_records(group)
        order = cancel_order(records, self._manager.running_ids)
        if not order or self._popup_open:
            return
        choice = self._choose(
            self.tr("Cancel remaining"),
            self.tr("Cancel the {} unfinished downloads of “{}” and delete "
                    "their partial files? Finished ones are kept.").format(
                        len(order), group.title), "",
            [("cancel", self.tr("Cancel remaining"))])
        if choice != "cancel":
            return
        # The state may have changed while the popup was open.
        order = cancel_order(self._group_records(group), self._manager.running_ids)
        self._controller.cancel_many(order)

    def apply_filter(self) -> None:
        """Hide the rows that the search and filters leave out. The rows stay in
        the table, so nothing is rebuilt."""
        manager, flt = self._manager, self.filter
        records = manager.records
        shown = 0
        hidden_rows = {}
        group_visible: dict[int, bool] = {}
        for entry in self._entries:
            if entry.is_header:
                continue
            record = manager.get(entry.record_id)
            if record is None:
                continue
            visible = flt.shows(record, manager, record.id in self._missing)
            shown += visible
            if not visible:
                hidden_rows[record.id] = record
            folded = (entry.group is not None
                      and entry.group.key in self._collapsed
                      and not flt.causes_warning(record, manager))
            self.table.setRowHidden(self._row_of[record.id], not visible or folded)
            if entry.group is not None:
                group_visible[entry.group.key] = (
                    group_visible.get(entry.group.key, False) or visible)
        for key, (row, _header) in self._headers.items():
            self.table.setRowHidden(row, not group_visible.get(key, False))
        self.filter_bar.setVisible(bool(records))
        self.filter_bar.show_state(shown, len(records))
        self.empty.setVisible(not records)
        self.no_match.setVisible(bool(records) and shown == 0)
        self.table.setVisible(shown > 0)
        self._stretch.setVisible(shown == 0)
        self._tell_about_hidden_finishes(hidden_rows)

    def _tell_about_hidden_finishes(self, hidden: dict) -> None:
        """A download that just finished and doesn't match the filters leaves
        the list; say so, so that it doesn't seem to vanish."""
        unfinished = {r.id for r in self._manager.records if r.is_unfinished}
        before, self._unfinished = self._unfinished, unfinished
        for record_id in (before or set()) - unfinished:
            record = hidden.get(record_id)
            if record is not None and not record.is_unfinished:
                name = record.file_path.stem if record.file_path else record.file_name
                self.show_message(self.tr(
                    "Finished: {} (hidden by the current filters)").format(name))

    def clear_filter(self) -> None:
        self.filter.clear()
        self.filter_bar.reset_text()
        self.apply_filter()

    def _show_queue_button(self) -> None:
        manager = self._manager
        self.queue_button.setVisible(manager.queue_active or manager.queue_paused)
        if manager.queue_paused:
            self.queue_button.setText(self.tr("Resume queue"))
            self.queue_button.setToolTip(self.tr(
                "Start the waiting downloads again."))
        else:
            self.queue_button.setText(self.tr("Pause queue"))
            self.queue_button.setToolTip(self.tr(
                "Pause the running download and start nothing else."))

    def _toggle_queue(self) -> None:
        if self._popup_open:
            return
        if self._manager.queue_paused:
            self._controller.resume_queue()
        else:
            self._controller.pause_queue()

    def _show_holds(self) -> None:
        """A warning bar for each reason that holds waiting downloads."""
        now = time.time()
        shown = {}
        for hold in self._manager.active_holds():
            if self._manager.waiting_on(hold):
                shown[hold.scope] = hold
        for scope in [s for s in self._hold_bars if s not in shown]:
            bar = self._hold_bars.pop(scope)
            self.floating.remove_card(bar["widget"])
        for scope, hold in shown.items():
            key = (hold.kind, hold.record_id)
            bar = self._hold_bars.get(scope)
            if bar is None:
                bar = self._new_hold_bar(scope)
                self._hold_bars[scope] = bar
            bar["hold"] = hold
            if bar["key"] != key:  # only then: it would close "See more"
                bar["key"] = key
                bar["warning"].set_text(*hold_text(hold.kind, hold.site))
            since = None if hold.since is None else now - hold.since
            bar["ago"].setText(ago_text(since))
        self._place_floating()

    def _new_hold_bar(self, scope: str) -> dict:
        widget = QWidget()
        widget.setObjectName("card")
        widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(widget)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)
        warning = ShortWarning("", "")
        # "See more" changes the card's height.
        warning.linkActivated.connect(
            lambda _link: QTimer.singleShot(0, self._place_floating))
        ago = plain_label("muted")
        retry = QPushButton(self.tr("Retry now"))
        retry.clicked.connect(lambda _checked=False: self._retry_hold(scope))
        side = QVBoxLayout()
        side.addWidget(retry)
        side.addWidget(ago)
        side.addStretch(1)
        row.addWidget(warning, 1)
        row.addLayout(side)
        self.floating.add_card(widget)
        return {"widget": widget, "warning": warning, "ago": ago, "key": None,
                "hold": None}

    def _retry_hold(self, scope: str) -> None:
        bar = self._hold_bars.get(scope)
        if bar is None or bar["hold"] is None or self._popup_open:
            return
        hold = bar["hold"]
        if hold.needs_confirmation(time.time()):
            choice = self._choose(
                self.tr("Retry now"),
                self.tr("It may be less than an hour since {} limited "
                        "requests. Trying again sooner can make it limit them "
                        "longer. Retry now anyway?").format(hold.site),
                "", [("retry", self.tr("Retry now"))])
            if choice != "retry":
                return
        self._controller.resume(hold.record_id)

    # ----- actions -----

    def select_record(self, record_id: int) -> None:
        """Highlight one row (used by the duplicate popup)."""
        if record_id in self._row_of:
            for entry in self._entries:
                if entry.record_id == record_id and entry.group is not None:
                    self._collapsed.discard(entry.group.key)   # show it
            self._show_headers()
            self.apply_filter()
            row = self._row_of[record_id]
            self.table.selectRow(row)
            self.table.scrollToItem(self.table.item(row, _NAME))

    def ask_duplicate(self, record, new_connection) -> str | None:
        """The popup for a download that is already in the list. Returns
        "resume", "error", "show", or None for Close."""
        manager = self._manager
        names = {ConnectionMode.DIRECT: self.tr("Direct"),
                 ConnectionMode.SYSTEM_PROXY: self.tr("System proxy")}
        text = self.tr("This download is already in the list.")
        old = record.request.connection
        if old is not new_connection:
            text += "\n" + self.tr(
                "It uses {}, not the {} connection you just chose. It keeps "
                "{}. To change it, open its Details first.").format(
                    names[old], names[new_connection], names[old])
        if (manager.is_running(record.id) or manager.is_waiting(record.id)
                or manager.retry_waiting(record.id)):
            choices = [("show", self.tr("Show in list"))]
        elif record.state is RecordState.ERROR:
            choices = [("error", self.tr("Show error"))]
        else:
            choices = [("resume", self.tr("Resume existing"))]
        if (choices[0][0] != "show" and old is ConnectionMode.DIRECT):
            text += "\n" + self.tr(
                "Direct is selected. It may expose your own IP address.")
        return self._choose(self.tr("Already in the list"), text, "", choices)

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
        elif action is Action.START:
            self._controller.start_now(record_id)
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
        if not record.is_unfinished or self._manager.is_running(record.id):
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
            self.tr("Remove all {} finished downloads from the list, including "
                    "any hidden by the search or filters? Their files are "
                    "kept.").format(sum(1 for r in self._manager.records
                                        if not r.is_unfinished)),
            "", [("clear", self.tr("Clear history"))])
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
