"""A one-line label that cuts long text with "..." and can be clicked."""

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QLabel, QSizePolicy


class ElidedLabel(QLabel):
    clicked = Signal()

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self._full = text
        self._suffix = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(text)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt's name)
        self._full = text
        self.setToolTip(text)
        self.update()

    def set_suffix(self, text: str) -> None:
        """Text after the label's text that is never cut, e.g. a length."""
        self._suffix = text
        self.update()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, super().minimumSizeHint().height())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, self.fontMetrics().height() + 6)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setPen(self.palette().windowText().color())
        metrics = self.fontMetrics()
        align = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        suffix = f" {self._suffix}" if self._suffix else ""
        suffix_width = metrics.horizontalAdvance(suffix)
        text = metrics.elidedText(
            self._full, Qt.TextElideMode.ElideRight,
            max(0, self.width() - suffix_width))
        painter.drawText(self.rect(), align, text)
        if suffix:
            painter.setPen(self.palette().placeholderText().color())
            left = metrics.horizontalAdvance(text)
            painter.drawText(self.rect().adjusted(left, 0, 0, 0), align, suffix)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)
