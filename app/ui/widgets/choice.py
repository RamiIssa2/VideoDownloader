"""A drop-down list whose items follow the style sheet (hover colour and so on)."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QComboBox, QStyledItemDelegate


class Choice(QComboBox):
    def __init__(self) -> None:
        super().__init__()
        # Qt's default item drawing ignores the style sheet's item rules.
        self.setItemDelegate(QStyledItemDelegate(self))
        # The default (wheel focus) lets the wheel itself give the dropdown focus,
        # so only a click or Tab may focus it.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Scrolling a page must not change a dropdown the pointer passes over.
        # Only a dropdown that was clicked (has focus) reacts to the wheel.
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()
