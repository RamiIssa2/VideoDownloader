"""The app's own icon (window, taskbar, notifications).

To use a new logo, replace app/ui/assets/app.ico (see packaging/README.md)."""

from PySide6.QtGui import QIcon

from app.infra.paths import ASSETS_DIR


def app_icon() -> QIcon:
    return QIcon(str(ASSETS_DIR / "app.ico"))
