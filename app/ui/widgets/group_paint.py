"""A widget that paints its own group tint and left line.

The cells of a playlist's rows and its header use this instead of style sheet
rules, because a style sheet background was lost when a row was hidden and shown
again (folding and unfolding a group)."""

from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from app.ui.theme import COLORS

LINE_WIDTH = 3          # a video's line
HEADER_LINE_WIDTH = 5   # the header's line is thicker and a little lighter


class GroupPainted(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._tint: QColor | None = None
        self._line = 0
        self._line_color = QColor(COLORS["accent"])

    def set_group(self, tint: str | None, line: int = 0,
                  line_color: str | None = None) -> None:
        """tint: a colour from the theme, or None for an ordinary row. line: the
        width of the blue line on the left edge (0: none)."""
        self._tint = QColor(tint) if tint else None
        self._line = line
        self._line_color = QColor(line_color or COLORS["accent"])
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._tint is None:
            return
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._tint)
        if self._line:
            painter.fillRect(0, 0, self._line, self.height(), self._line_color)
