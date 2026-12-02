"""Warnings that float over the page instead of pushing the table down.

Toast: a short message that fades away by itself.
FloatingPanel: sits at the top right of its page and holds the toast and any
cards that stay until the problem is solved."""

from PySide6.QtCore import QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QVBoxLayout, QWidget

SHOW_SECONDS = 7
FADE_MILLISECONDS = 2000


class Toast(QLabel):
    changed = Signal()  # shown or hidden: the panel must be resized

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("toast")
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._fade = QPropertyAnimation(self._effect, b"opacity", self)
        self._fade.setDuration(FADE_MILLISECONDS)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.finished.connect(self.dismiss)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SHOW_SECONDS * 1000)
        self._timer.timeout.connect(self._fade.start)
        self.hide()

    def show_text(self, text: str) -> None:
        """Show the message; it starts fading after a few seconds. An empty
        text removes it at once."""
        if not text:
            self.dismiss()
            return
        self._fade.stop()
        self._effect.setOpacity(1.0)
        self.setText(text)
        self.show()
        self._timer.start()
        self.changed.emit()

    def dismiss(self) -> None:
        self._timer.stop()
        self._fade.stop()
        self.setText("")
        self.hide()
        self.changed.emit()


class FloatingPanel(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("floating")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.toast = Toast()
        layout.addWidget(self.toast)
        self.hide()

    def add_card(self, card: QWidget) -> None:
        self.layout().insertWidget(0, card)  # above the toast

    def remove_card(self, card: QWidget) -> None:
        self.layout().removeWidget(card)
        card.deleteLater()

    def place(self, page_width: int, top: int) -> None:
        """Top right of the page, below the buttons; hidden when empty."""
        layout = self.layout()
        shown = any(not layout.itemAt(i).widget().isHidden()
                    for i in range(layout.count()))
        self.setVisible(shown)
        if not shown:
            return
        width = max(300, min(page_width - 56, 680))
        self.setFixedWidth(width)
        layout.activate()
        height = layout.heightForWidth(width) if layout.hasHeightForWidth() else -1
        self.setFixedHeight(height if height > 0 else layout.sizeHint().height())
        self.move(max(0, page_width - 28 - width), top)
        self.raise_()
