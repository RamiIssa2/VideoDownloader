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

    def showPopup(self) -> None:  # noqa: N802 (Qt's name)
        # The list is wide enough for its longest item, e.g. a long folder path.
        metrics = self.view().fontMetrics()
        widest = max((metrics.horizontalAdvance(self.itemText(i))
                      for i in range(self.count())), default=0)
        self.view().setMinimumWidth(max(self.width(), widest + 40))
        super().showPopup()

    def wheelEvent(self, event: QWheelEvent) -> None:
        # Scrolling a page must not change a dropdown the pointer passes over.
        # Only a dropdown that was clicked (has focus) reacts to the wheel.
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()
