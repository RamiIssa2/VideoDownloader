"""The Downloads table, with a tint behind the whole row for the rows of a
playlist group (cells, gaps between them and the cells without widgets)."""

from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QTableWidget


class GroupTable(QTableWidget):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        self._tints: dict[int, QColor] = {}

    def set_row_tints(self, tints: dict[int, str]) -> None:
        """Row number -> colour, for the rows that belong to a group."""
        self._tints = {row: QColor(color) for row, color in tints.items()}
        self.viewport().update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self.viewport())
        width = self.viewport().width()
        for row, color in self._tints.items():
            if not self.isRowHidden(row):
                painter.fillRect(0, self.rowViewportPosition(row), width,
                                 self.rowHeight(row), color)
        painter.end()
        super().paintEvent(event)
