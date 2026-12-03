"""Collapsible section with the connection choice. Pages can add rows to it."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core.models import ConnectionMode
from app.ui.widgets.choice import Choice
from app.ui.widgets.short_warning import ShortWarning


class AdvancedSettings(QWidget):
    connection_changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.toggle = QToolButton()
        self.toggle.setCheckable(True)
        self.toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.toggle.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        layout.addWidget(self.toggle)

        self._body = QWidget()
        self.form = QFormLayout(self._body)
        self.form.setContentsMargins(18, 0, 0, 0)
        self.connection = Choice()
        self.connection.addItem(
            self.tr("System proxy"), ConnectionMode.SYSTEM_PROXY.value)
        self.connection.addItem(self.tr("Direct"), ConnectionMode.DIRECT.value)
        self.form.addRow(self.tr("Connection"), self.connection)
        self.warning = ShortWarning(
            self.tr("Direct may expose your own IP address."),
            self.tr(
                "Direct skips the system proxy, so websites and your internet "
                "provider may see your own IP address. Use it only if that is "
                "safe for you.\n\n"
                "If System proxy doesn't work, check whether a VPN is on; turning "
                "it off may help. Without it, even System proxy may show your own "
                "IP address, so turn it off only if that is safe for you."))
        self.form.addRow(self.warning)
        layout.addWidget(self._body)

        self._body.setVisible(False)
        self.warning.setVisible(False)
        self._update_title()
        self.toggle.toggled.connect(self._set_expanded)
        self.connection.currentIndexChanged.connect(self._on_changed)

    def mode(self) -> ConnectionMode:
        return ConnectionMode(self.connection.currentData())

    def set_mode(self, mode: ConnectionMode) -> None:
        self.connection.setCurrentIndex(
            1 if mode is ConnectionMode.DIRECT else 0)

    def show_section(self) -> None:
        """Open the section, e.g. so that the Direct warning can be seen."""
        self.toggle.setChecked(True)

    def _set_expanded(self, expanded: bool) -> None:
        self._body.setVisible(expanded)
        self.toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)

    def _update_title(self) -> None:
        # The current connection stays visible while the section is closed.
        self.toggle.setText(self.tr("Advanced settings (connection: {})")
                            .format(self.connection.currentText()))

    def _on_changed(self) -> None:
        self.warning.set_expanded(False)
        self.warning.setVisible(self.mode() is ConnectionMode.DIRECT)
        self._update_title()
        self.connection_changed.emit()
