"""Place a popup panel under a button so that all of it stays on the screen."""

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QWidget


def show_under(panel: QWidget, button: QWidget, to_left: bool = False) -> None:
    """Under the button (opening to the right, or to the left if to_left: the
    right edges line up); above it if there is no room below; never outside
    the screen the button is on."""
    panel.adjustSize()
    screen = button.screen().availableGeometry()
    below = button.mapToGlobal(QPoint(0, button.height() + 4))
    above_y = button.mapToGlobal(QPoint(0, 0)).y() - 4 - panel.height()
    x, y = below.x(), below.y()
    if to_left:
        x = button.mapToGlobal(QPoint(button.width(), 0)).x() - panel.width()
    if y + panel.height() > screen.bottom() and above_y >= screen.top():
        y = above_y
    x = max(screen.left(), min(x, screen.right() - panel.width()))
    y = max(screen.top(), min(y, screen.bottom() - panel.height()))
    panel.move(QPoint(x, y))
    panel.show()
