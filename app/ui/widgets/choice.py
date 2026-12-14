"""A drop-down list whose items follow the style sheet (hover colour and so on)."""

from PySide6.QtCore import QEvent, QObject, QPoint, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication, QComboBox, QStyledItemDelegate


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


class _MoveOnShow(QObject):
    """Moves the list as it is shown, before anything is drawn, so it never
    appears below the box first."""

    def __init__(self, box: "DropUpChoice") -> None:
        super().__init__(box)
        self._box = box

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's name)
        if event.type() == QEvent.Type.Show:
            self._box.place_list(watched)
        return False


class DropUpChoice(Choice):
    """Its list opens above it, with the right edges level (for a dropdown in
    the bottom right corner), and its arrow points up."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("dropUp")
        # No sliding animation: it would start below the box.
        QApplication.setEffectEnabled(Qt.UIEffect.UI_AnimateCombo, False)
        self._mover = _MoveOnShow(self)
        self.view().window().installEventFilter(self._mover)

    def place_list(self, frame) -> None:
        top_left = self.mapToGlobal(QPoint(0, 0))
        frame.move(top_left.x() + self.width() - frame.width(),
                   top_left.y() - frame.height())

    def showPopup(self) -> None:  # noqa: N802 (Qt's name)
        super().showPopup()
        self.place_list(self.view().window())     # in case the first move was undone
