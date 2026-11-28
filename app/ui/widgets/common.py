"""Small helpers used by several widgets."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel


def plain_label(object_name: str = "") -> QLabel:
    label = QLabel()
    label.setObjectName(object_name)
    # Titles come from websites: never interpret them as rich text.
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label
