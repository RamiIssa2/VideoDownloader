"""The Name cell: website badge, file name, and an always-visible Details button.

A name that doesn't fit is cut with "...". Hovering over the name underlines it; clicking it opens the details."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QWidget

from app.core.formatting import elide_text
from app.ui.icons import icon
from app.ui.theme import DARK


class _NameLabel(QLabel):
    clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._text = ""
        self._hover = False
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

    def set_name(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.updateGeometry()
            self.update()

    def _metrics(self) -> QFontMetrics:
        font = self.font()
        font.setUnderline(self._hover)
        return QFontMetrics(font)

    def sizeHint(self) -> QSize:
        metrics = self._metrics()
        return QSize(metrics.horizontalAdvance(self._text) + 2, metrics.height() + 4)

    def minimumSizeHint(self) -> QSize:
        return QSize(40, self._metrics().height() + 4)

    def shown_text(self) -> str:
        return elide_text(
            self._text, self.width(), self._metrics().horizontalAdvance)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        font = self.font()
        font.setUnderline(self._hover)
        painter.setFont(font)
        painter.setPen(DARK["text"])
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignLeft
                         | Qt.AlignmentFlag.AlignVCenter, self.shown_text())

    def enterEvent(self, event) -> None:
        self._hover = True
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()


class NameCell(QWidget):
    details_requested = Signal()

    def __init__(self, details_text: str) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 4, 0)
        layout.setSpacing(8)
        self.badge = QLabel()
        self.badge.setFixedSize(20, 20)
        self.name = _NameLabel()
        self.name.clicked.connect(self.details_requested)
        self.info = QToolButton()
        self.info.setObjectName("rowButton")
        self.info.setAutoRaise(True)
        self.info.setIcon(icon("info"))
        self.info.setIconSize(QSize(18, 18))
        self.info.setToolTip(details_text)
        self.info.setAccessibleName(details_text)
        self.info.clicked.connect(lambda _checked=False: self.details_requested.emit())
        layout.addWidget(self.badge)
        layout.addWidget(self.name)
        layout.addWidget(self.info)
        layout.addStretch(1)

    def set_indent(self, pixels: int) -> None:
        """Move the cell's content right (for the videos of a playlist)."""
        self.layout().setContentsMargins(6 + pixels, 0, 4, 0)

    def show_row(self, name: str, badge: str, tooltip: str) -> None:
        self.badge.setPixmap(icon(badge).pixmap(20, 20))
        self.name.set_name(name)
        self.name.setToolTip(tooltip)  # the full name, for a cut one
