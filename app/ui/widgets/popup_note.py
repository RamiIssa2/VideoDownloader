"""A small card of text that floats above a widget, over the page, so nothing
moves. It is an ordinary child widget (not a Qt popup, which would take over
the mouse): a click anywhere else in the app closes it, and the click still
works as usual."""

import html

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, Signal
from PySide6.QtWidgets import QApplication, QLabel, QWidget


class PopupNote(QLabel):
    closed = Signal()

    def __init__(self, parent: QWidget, text: str, width: int = 340) -> None:
        super().__init__(parent)
        self.setObjectName("popupCard")
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setText(html.escape(text).replace("\n", "<br>"))
        self.setFixedWidth(width)
        self.adjustSize()
        self._anchor: QWidget | None = None
        self.hide()

    def show_above(self, anchor: QWidget) -> None:
        """Bottom-left corner of the card just above `anchor`'s top-left."""
        self._anchor = anchor
        self.adjustSize()
        parent = self.parentWidget()
        spot = anchor.mapTo(parent, QPoint(0, 0))
        x = max(0, min(spot.x(), parent.width() - self.width()))
        self.move(x, max(0, spot.y() - self.height() - 6))
        self.raise_()
        self.show()
        QApplication.instance().installEventFilter(self)

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        QApplication.instance().removeEventFilter(self)
        super().hideEvent(event)
        self.closed.emit()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.MouseButtonPress and self.isVisible():
            widget = watched if isinstance(watched, QWidget) else None
            inside = widget is not None and (
                self.isAncestorOf(widget) or widget is self)
            if not inside:
                self.hide()          # the click itself goes on to its target
        return False
