"""Small helpers used by several widgets."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel


class WrapLabel(QLabel):
    """A word-wrapped label that always keeps the height its text needs.
    Without this, Qt can squeeze it in a short window, and text overlaps."""

    def setText(self, text: str) -> None:
        super().setText(text)
        self._keep_height()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._keep_height()

    def _keep_height(self) -> None:
        # Apply the theme first. Until a label is shown it still has Qt's smaller
        # default font, and would reserve too little height.
        self.ensurePolished()
        self.setMinimumHeight(0)  # or the old minimum affects the new height
        height = self.heightForWidth(self.width())
        if height > 0:
            self.setMinimumHeight(height)


def plain_label(object_name: str = "") -> QLabel:
    label = WrapLabel()
    label.setObjectName(object_name)
    # Titles come from websites: never interpret them as rich text.
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label
