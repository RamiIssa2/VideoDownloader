"""One setting of the Settings page: the name (and its note) on the left, the
control on the right, a faint line below. The row lights up under the mouse, so
the eye can follow it from the name to the control."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QWheelEvent
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget)

from app.ui.theme import COLORS
from app.ui.widgets.common import plain_label


class _Slider(QSlider):
    """Only a click or Tab gives it focus, and only then the wheel moves it:
    scrolling the page must not change a setting."""

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(32)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt's name)
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        # A style sheet takes away Qt's tick marks, so they are drawn here:
        # one for each step, under the groove.
        steps = self.maximum() - self.minimum()
        if steps < 1:
            return
        # Drawn in device pixels, so every tick is exactly as thick as the
        # others (on a scaled screen a one pixel line would vary).
        painter = QPainter(self)
        ratio = self.devicePixelRatioF()
        painter.scale(1 / ratio, 1 / ratio)
        colour = QColor(COLORS["muted"])
        width = round(self.width() * ratio)
        edge = round(8 * ratio)
        y = round((self.height() // 2 + 8) * ratio)
        height = round(4 * ratio)
        thick = max(1, round(ratio))
        for i in range(steps + 1):
            x = edge + round(i * (width - 2 * edge) / steps)
            painter.fillRect(x - thick // 2, y, thick, height, colour)


class StepSlider(QWidget):
    """A slider with fixed steps and the chosen value written next to it.
    steps: [(value, text), ...] in order."""

    changed = Signal(object)         # the value (only when the person moves it)

    def __init__(self, steps: list[tuple[object, str]]) -> None:
        super().__init__()
        self._steps = steps
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.slider = _Slider()
        self.slider.setRange(0, len(steps) - 1)
        self.slider.setPageStep(1)
        self.slider.setTickInterval(1)
        self.slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.slider.setMinimumWidth(240)
        self.slider.valueChanged.connect(self._moved)
        row.addWidget(self.slider)
        self.value_label = QLabel()
        self.value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        metrics = self.value_label.fontMetrics()
        self.value_label.setMinimumWidth(
            max(metrics.horizontalAdvance(text) for _v, text in steps) + 8)
        row.addWidget(self.value_label)
        self._show(0)

    def _show(self, index: int) -> None:
        self.value_label.setText(self._steps[index][1])

    def _moved(self, index: int) -> None:
        self._show(index)
        self.changed.emit(self._steps[index][0])

    def value(self):
        return self._steps[self.slider.value()][0]

    def set_value(self, value) -> None:
        """Show a value; one that is not a step shows at the nearest step."""
        numbers = [v for v, _t in self._steps]
        if value in numbers:
            index = numbers.index(value)
        else:
            index = min(range(len(numbers)), key=lambda i: abs(numbers[i] - value))
        self.slider.blockSignals(True)
        self.slider.setValue(index)
        self.slider.blockSignals(False)
        self._show(index)


class SettingRow(QFrame):
    def __init__(self, text: str, control: QWidget, note: str = "",
                 extras: tuple[QWidget, ...] = ()) -> None:
        super().__init__()
        self.setObjectName("settingRow")
        self.control = control
        column = QVBoxLayout(self)
        column.setContentsMargins(10, 9, 10, 9)
        column.setSpacing(4)
        self._top = QWidget()
        top = QHBoxLayout(self._top)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(16)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        # Names stay on the left, whatever the language (Arabic text would
        # otherwise move to the right).
        self.label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute
                                | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.label, 1)
        top.addWidget(control, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        column.addWidget(self._top)
        if isinstance(control, QCheckBox):
            control.setAccessibleName(text)
        if note:
            label = plain_label("muted")
            label.setText(note)
            label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft
                                | Qt.AlignmentFlag.AlignAbsolute)
            column.addWidget(label)
        for extra in extras:
            column.addWidget(extra)
        column.addStretch(1)       # extra height must not move the texts

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        # A tick box is also switched by a click on its name.
        if (isinstance(self.control, QCheckBox) and self.control.isEnabled()
                and event.button() == Qt.MouseButton.LeftButton
                and event.position().y() < self._top.geometry().bottom()):
            self.control.toggle()
        super().mouseReleaseEvent(event)
