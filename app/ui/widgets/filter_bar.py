"""The search box, the Filters panel, Clear and the "Showing X of Y" line."""

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.filters import RecordFilter


class _SearchBox(QLineEdit):
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.clear()  # the text change updates the list
            return
        super().keyPressEvent(event)


class _FilterPanel(QFrame):
    """A small panel that closes when the person clicks outside it."""

    changed = Signal()

    def __init__(self, parent: QWidget, flt: RecordFilter) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("filterPanel")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._filter = flt
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(14, 12, 14, 12)
        self._layout.setSpacing(4)

    def fill(self, found: dict[str, list[str]]) -> None:
        """Rebuild the choices from what exists in the list now."""
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        flt = self._filter
        groups = ((self.tr("Website"), found["sites"], flt.sites),
                  (self.tr("Status"), found["statuses"], flt.statuses),
                  (self.tr("Type"), found["types"], flt.types),
                  (self.tr("File format"), found["formats"], flt.formats))
        for title, values, chosen in groups:
            if not values:
                continue
            heading = QLabel(title)
            heading.setObjectName("muted")
            self._layout.addWidget(heading)
            for value in values:
                box = QCheckBox(value)
                box.setChecked(value in chosen)
                box.toggled.connect(
                    lambda on, v=value, c=chosen: self._toggle(c, v, on))
                self._layout.addWidget(box)
        keep = QCheckBox(self.tr("Keep unfinished downloads visible"))
        keep.setObjectName("filterKeep")  # not indented: it is not a choice
        keep.setChecked(flt.keep_unfinished)
        keep.setToolTip(self.tr(
            "Running, waiting, paused, on-hold and failed downloads stay in "
            "the list even when they don't match."))
        keep.toggled.connect(self._keep)
        self._layout.addSpacing(8)
        self._layout.addWidget(keep)
        self.adjustSize()

    def _toggle(self, chosen: set, value: str, on: bool) -> None:
        (chosen.add if on else chosen.discard)(value)
        self.changed.emit()

    def _keep(self, on: bool) -> None:
        self._filter.keep_unfinished = on
        self.changed.emit()


class FilterBar(QWidget):
    changed = Signal()
    clear_requested = Signal()

    def __init__(self, flt: RecordFilter) -> None:
        super().__init__()
        self.filter = flt
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.search = _SearchBox()
        self.search.setPlaceholderText(self.tr("Search downloads"))
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(self.tr("Search downloads"))
        self.search.textChanged.connect(self._text_changed)
        self.button = QPushButton()
        self.button.setToolTip(self.tr("Filter the list"))
        self.button.clicked.connect(lambda _checked=False: self._open())
        self.clear = QPushButton(self.tr("Clear"))
        self.clear.setObjectName("quiet")
        self.clear.clicked.connect(lambda _checked=False: self.clear_requested.emit())
        self.count = QLabel()
        self.count.setObjectName("muted")
        row.addWidget(self.search, 1)
        row.addWidget(self.button)
        row.addWidget(self.clear)
        row.addWidget(self.count)
        self.panel = _FilterPanel(self, flt)
        self.panel.changed.connect(self.changed.emit)
        self._options: dict[str, list[str]] = {
            "sites": [], "statuses": [], "types": [], "formats": []}
        self.show_state(0, 0)

    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def set_options(self, found: dict[str, list[str]]) -> None:
        self._options = found

    def reset_text(self) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)

    def show_state(self, shown: int, total: int) -> None:
        """The button text, Clear, and "Showing X of Y" (only while hiding)."""
        groups = self.filter.groups_on
        self.button.setText(self.tr("Filters") if not groups
                            else self.tr("Filters ({})").format(groups))
        self.clear.setVisible(self.filter.is_active)
        self.count.setVisible(self.filter.is_active and shown < total)
        self.count.setText(self.tr("Showing {} of {}").format(shown, total))

    def _text_changed(self, text: str) -> None:
        self.filter.text = text
        self.changed.emit()

    def _open(self) -> None:
        self.panel.fill(self._options)
        corner = self.button.mapToGlobal(QPoint(0, self.button.height() + 4))
        self.panel.move(corner)
        self.panel.show()
