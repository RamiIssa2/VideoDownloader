"""The Logs page: the app's log as a table, newest entry first, read-only."""

from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.infra.log_reader import (
    DEBUG,
    ERROR,
    GROUPS,
    INFO,
    PAGE_SIZE,
    WARNING,
    copy_text,
    filter_entries,
    page_count,
    page_of,
    read_entries,
    signature,
    sort_entries,
)
from app.ui.theme import COLORS, notifier
from app.ui.widgets.choice import Choice
from app.ui.widgets.popup_place import show_under
from app.ui.widgets.page_header import INDENT, PageHeader
from app.ui.widgets.common import plain_label

_COLOUR_KEYS = {DEBUG: "muted", WARNING: "warning", ERROR: "error"}


class TypeFilter(QPushButton):
    """The Filters button: opens a small panel like the one of the Downloads
    page. For now it holds the types; more filters can be added to it later.
    All types are ticked at first."""

    changed = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._on = set(GROUPS)
        self.panel = QFrame(self, Qt.WindowType.Popup)
        self.panel.setObjectName("filterPanel")
        column = QVBoxLayout(self.panel)
        column.setContentsMargins(14, 12, 14, 12)
        column.setSpacing(4)
        heading = QLabel(self.tr("Type"))
        heading.setObjectName("muted")
        column.addWidget(heading)
        self._boxes = {}
        for group, text in ((DEBUG, self.tr("Debug")), (INFO, self.tr("Info")),
                            (WARNING, self.tr("Warning")),
                            (ERROR, self.tr("Error"))):
            box = QCheckBox(text)
            box.setChecked(True)
            box.toggled.connect(lambda on, g=group: self._toggle(g, on))
            self._boxes[group] = box
            column.addWidget(box)
        self.clicked.connect(lambda _c=False: self._open())
        self._label()

    def wanted(self) -> set[str]:
        return set(self._on)

    def _toggle(self, group: str, on: bool) -> None:
        (self._on.add if on else self._on.discard)(group)
        self._label()
        self.changed.emit()

    def _label(self) -> None:
        self.setText(self.tr("Filters") if len(self._on) == len(GROUPS)
                     else self.tr("Filters ({})").format(1))

    def _open(self) -> None:
        show_under(self.panel, self)


class LogPage(QWidget):
    def __init__(self, logs_dir: Path) -> None:
        super().__init__()
        self._logs_dir = logs_dir
        self._entries = []          # all entries, oldest first
        self._results = []          # filtered and sorted
        self._shown = []            # the current page
        notifier.changed.connect(self._recolour)
        self._page = 0
        self._signature = None
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        page.addWidget(PageHeader(self.tr("Logs")))
        holder = QWidget()                 # the content, indented under the title
        page.addWidget(holder, 1)
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(28 + INDENT, 0, 28, 22)
        layout.setSpacing(10)
        note = plain_label("muted")
        note.setText(self.tr(
            "Links and your Windows user name are shortened in the log, but "
            "look it over before you share it."))
        layout.addWidget(note)

        row = QHBoxLayout()
        row.setSpacing(14)
        self.types = TypeFilter(self)
        self.types.changed.connect(self._changed)
        row.addWidget(self.types)
        row.addStretch(1)
        row.addWidget(QLabel(self.tr("Sort")))
        self.sort = Choice()
        for key, text in (
                ("date_desc", self.tr("Date ↓ (newest first)")),
                ("date_asc", self.tr("Date ↑ (oldest first)")),
                ("type_desc", self.tr("Type ↓ (most serious first)")),
                ("type_asc", self.tr("Type ↑ (least serious first)"))):
            self.sort.addItem(text, key)
        self.sort.currentIndexChanged.connect(lambda _i: self._changed())
        row.addWidget(self.sort)
        layout.addLayout(row)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.refresh_button = QPushButton(self.tr("Refresh"))
        self.refresh_button.clicked.connect(lambda _c=False: self.refresh())
        buttons.addWidget(self.refresh_button)
        self.copy_page_button = QPushButton(self.tr("Copy page"))
        self.copy_page_button.clicked.connect(lambda _c=False: self._copy(False))
        buttons.addWidget(self.copy_page_button)
        self.copy_all_button = QPushButton(self.tr("Copy all results"))
        self.copy_all_button.clicked.connect(lambda _c=False: self._copy(True))
        buttons.addWidget(self.copy_all_button)
        self.folder_button = QPushButton(self.tr("Open logs folder"))
        self.folder_button.clicked.connect(lambda _c=False: self._open_folder())
        buttons.addWidget(self.folder_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            [self.tr("Date and time"), self.tr("Type"), self.tr("Message")])
        header = self.table.horizontalHeader()
        # Fixed widths and heights: measuring the contents of hundreds of rows
        # made the page freeze.
        metrics = self.table.fontMetrics()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(
            0, metrics.horizontalAdvance("0000-00-00 00:00:00") + 30)
        self.table.setColumnWidth(1, metrics.horizontalAdvance("Warning") + 40)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.itemSelectionChanged.connect(self._show_detail)
        layout.addWidget(self.table, 1)

        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.detail.setPlaceholderText(self.tr("Click an entry to read all of it."))
        self.detail.setFixedHeight(150)
        layout.addWidget(self.detail)

        pager = QHBoxLayout()
        self.prev_button = QPushButton()
        self.prev_button.clicked.connect(lambda _c=False: self._turn(-1))
        pager.addWidget(self.prev_button)
        self.status = plain_label("muted")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pager.addWidget(self.status, 1)
        self.next_button = QPushButton()
        self.next_button.clicked.connect(lambda _c=False: self._turn(1))
        pager.addWidget(self.next_button)
        layout.addLayout(pager)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().showEvent(event)
        # Current when opened, but the files are only read again if they changed.
        if signature(self._logs_dir) != self._signature:
            self.refresh()

    def refresh(self) -> None:
        self._signature = signature(self._logs_dir)
        self._entries = read_entries(self._logs_dir)
        self._changed()

    def _wanted(self) -> set[str]:
        return self.types.wanted()

    def _changed(self) -> None:
        """A filter or the sort changed: start again from the first page."""
        self._results = sort_entries(
            filter_entries(self._entries, self._wanted()), self.sort.currentData())
        self._page = 0
        self._show_page()

    def _turn(self, step: int) -> None:
        self._page += step
        self._show_page()

    def _recolour(self) -> None:
        """The theme changed: the warning and error colours are new."""
        for row, entry in enumerate(self._shown):
            key = _COLOUR_KEYS.get(entry.group)
            item = self.table.item(row, 1)
            if key and item is not None:
                item.setForeground(QColor(COLORS[key]))

    def _show_page(self) -> None:
        pages = page_count(len(self._results))
        self._page = min(max(0, self._page), pages - 1)
        self._shown = page_of(self._results, self._page)
        self.table.setUpdatesEnabled(False)         # draw once, not per cell
        self.table.clearContents()
        self.table.setRowCount(len(self._shown))
        for row, entry in enumerate(self._shown):
            for column, text in enumerate(
                    (entry.when, entry.level.title(), entry.first_line)):
                item = QTableWidgetItem(text)
                key = _COLOUR_KEYS.get(entry.group)
                if key and column == 1:
                    item.setForeground(QColor(COLORS[key]))
                self.table.setItem(row, column, item)
        self.table.setUpdatesEnabled(True)
        self.detail.clear()
        self.table.scrollToTop()
        total = len(self._results)
        first = self._page * PAGE_SIZE + 1
        self.status.setText(
            self.tr("Page {} of {} · entries {}–{} of {}").format(
                self._page + 1, pages, f"{first:,}",
                f"{first + len(self._shown) - 1:,}", f"{total:,}")
            if total else self.tr("Nothing to show."))
        before, after = self._turn_names()
        self.prev_button.setText("‹ " + before)
        self.next_button.setText(after + " ›")
        self.prev_button.setEnabled(self._page > 0)
        self.next_button.setEnabled(self._page < pages - 1)

    def _turn_names(self) -> tuple[str, str]:
        """With a date sort the buttons say which way in time they go."""
        how = self.sort.currentData()
        if how == "date_desc":
            return self.tr("Newer"), self.tr("Older")
        if how == "date_asc":
            return self.tr("Older"), self.tr("Newer")
        return self.tr("Previous"), self.tr("Next")

    def _show_detail(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        if rows and rows[0].row() < len(self._shown):
            entry = self._shown[rows[0].row()]
            self.detail.setPlainText(f"{entry.when}  {entry.level}\n{entry.message}")

    def _copy(self, everything: bool) -> None:
        entries = self._results if everything else self._shown
        QGuiApplication.clipboard().setText(copy_text(entries))
        self.status.setText(
            self.tr("Copied {} entries, oldest first.").format(f"{len(entries):,}"))

    def _open_folder(self) -> None:
        self._logs_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._logs_dir)))
