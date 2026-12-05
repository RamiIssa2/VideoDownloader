"""Popups for the Downloads page: short questions, and one download's details."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from app.core.output import label
from app.core.models import ConnectionMode, DownloadMode
from app.core.table_view import record_error, website
from app.ui.widgets.choice import Choice
from app.ui.widgets.common import plain_label
from app.ui.widgets.short_warning import ShortWarning

_WIDTH = 480


class ChoiceDialog(QDialog):
    """A message, optional "See more" details, and buttons. Close is the default,
    and closing the window or pressing Esc chooses nothing."""

    def __init__(self, parent, title: str, message: str, details: str,
                 choices: list[tuple[str, str]]) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedWidth(_WIDTH)
        self.choice: str | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(14)
        if details:
            label = ShortWarning(message, details, object_name="")
            # The window grows when the details are opened.
            label.linkActivated.connect(lambda _link: self.adjustSize())
        else:
            label = plain_label()
            label.setText(message)
        layout.addWidget(label)

        row = QHBoxLayout()
        row.addStretch(1)
        for key, text in choices:
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(lambda _checked=False, k=key: self._choose(k))
            row.addWidget(button)
        close = QPushButton(self.tr("Close"))
        close.setDefault(True)
        close.clicked.connect(self.reject)
        row.addWidget(close)
        layout.addLayout(row)
        close.setFocus()

    def _choose(self, key: str) -> None:
        self.choice = key
        self.accept()


def describe_type(record) -> str:
    request = record.request
    text = request.mode.value.capitalize()
    if request.max_quality is not None and request.mode is not DownloadMode.AUDIO_ONLY:
        text += f", up to {request.max_quality}p"
    return text


def describe_format(record) -> str:
    """The format the download is saved as; older downloads have none."""
    return label(record.request.output)


class DetailsDialog(QDialog):
    """Everything about one download that the table leaves out."""

    def __init__(self, parent, record, can_change_connection: bool,
                 set_connection) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Download details"))
        self.setFixedWidth(560)
        self._record = record
        self._set_connection = set_connection  # returns False if not allowed
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(12)

        title = plain_label("videoTitle")
        title.setText(record.title)
        layout.addWidget(title)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(14)
        for label, value in (
            (self.tr("Type"), describe_type(record)),
            (self.tr("Format"), describe_format(record)),
            (self.tr("Website"), website(record.request.url)[1]),
            (self.tr("Folder"), str(record.request.folder)),
            (self.tr("File"), record.file_path.name if record.file_path
             else record.request.name or record.title),
        ):
            text = plain_label()
            text.setText(value)
            text.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(label, text)

        if record.playlist_id:
            text = plain_label()
            text.setText(self.tr("{}, video {} of {}").format(
                record.playlist_title or self.tr("(unnamed playlist)"),
                record.playlist_pos, record.playlist_total))
            form.addRow(self.tr("Playlist"), text)

        self.link = QLineEdit(record.request.url)
        self.link.setReadOnly(True)
        self.link.setCursorPosition(0)
        copy = QPushButton(self.tr("Copy link"))
        copy.setAutoDefault(False)
        copy.clicked.connect(
            lambda: QGuiApplication.clipboard().setText(record.request.url))
        link_row = QHBoxLayout()
        link_row.setSpacing(10)
        link_row.addWidget(self.link, 1)
        link_row.addWidget(copy)
        form.addRow(self.tr("Link"), link_row)

        self.connection = Choice()
        self.connection.addItem(
            self.tr("System proxy"), ConnectionMode.SYSTEM_PROXY.value)
        self.connection.addItem(self.tr("Direct"), ConnectionMode.DIRECT.value)
        self._show_connection()
        self.connection.setEnabled(can_change_connection)
        form.addRow(self.tr("Connection"), self.connection)
        layout.addLayout(form)

        self.warning = ShortWarning(
            self.tr("Direct may expose your own IP address."),
            self.tr(
                "Direct skips the system proxy, so websites and your internet "
                "provider may see your own IP address. Use it only if that is "
                "safe for you."))
        layout.addWidget(self.warning)
        self._update_warning()
        self.connection.currentIndexChanged.connect(self._on_connection)

        if record.error_kind:
            heading = plain_label("muted")
            heading.setText(self.tr("Last error"))
            layout.addWidget(heading)
            layout.addWidget(ShortWarning(*record_error(record)))

        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton(self.tr("Close"))
        close.setDefault(True)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)

    def _fit_later(self) -> None:
        # Resize only after the layout has noticed the shown or hidden text.
        # Resizing at once can ask Windows for a height that is too small.
        QTimer.singleShot(0, self.adjustSize)

    def _show_connection(self) -> None:
        self.connection.setCurrentIndex(
            1 if self._record.request.connection is ConnectionMode.DIRECT else 0)

    def _update_warning(self) -> None:
        self.warning.setVisible(
            self._record.request.connection is ConnectionMode.DIRECT)

    def _on_connection(self) -> None:
        mode = ConnectionMode(self.connection.currentData())
        if mode is self._record.request.connection:
            return
        if not self._set_connection(mode):  # e.g. it started in the meantime
            self._show_connection()
            self.connection.setEnabled(False)
        self._update_warning()
        self._fit_later()
