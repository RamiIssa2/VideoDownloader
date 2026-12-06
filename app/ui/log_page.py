"""The Logs page: the app's log, newest entry first, read-only."""

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.infra.log_reader import (
    copy_text,
    only_warnings,
    read_entries,
    show_text,
)
from app.ui.widgets.choice import Choice
from app.ui.widgets.common import plain_label


class LogPage(QWidget):
    def __init__(self, logs_dir: Path) -> None:
        super().__init__()
        self._logs_dir = logs_dir
        self._entries: list[str] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(12)
        heading = QLabel(self.tr("Logs"))
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)
        note = plain_label("muted")
        note.setText(self.tr(
            "The newest entry is at the top. Links and your Windows user name "
            "are shortened in the log, but look it over before you share it."))
        layout.addWidget(note)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.filter = Choice()
        self.filter.addItem(self.tr("All messages"), "all")
        self.filter.addItem(self.tr("Warnings and errors"), "warnings")
        self.filter.currentIndexChanged.connect(lambda _i: self._show())
        row.addWidget(self.filter)
        self.refresh_button = QPushButton(self.tr("Refresh"))
        self.refresh_button.clicked.connect(lambda _c=False: self.refresh())
        row.addWidget(self.refresh_button)
        self.copy_button = QPushButton(self.tr("Copy all"))
        self.copy_button.clicked.connect(lambda _c=False: self._copy())
        row.addWidget(self.copy_button)
        self.folder_button = QPushButton(self.tr("Open logs folder"))
        self.folder_button.clicked.connect(lambda _c=False: self._open_folder())
        row.addWidget(self.folder_button)
        row.addStretch(1)
        layout.addLayout(row)

        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.text, 1)
        self.status = plain_label("muted")
        layout.addWidget(self.status)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self.refresh()          # always current when the page is opened

    def refresh(self) -> None:
        self._entries = read_entries(self._logs_dir)
        self._show()

    def _shown(self) -> list[str]:
        return (only_warnings(self._entries)
                if self.filter.currentData() == "warnings" else self._entries)

    def _show(self) -> None:
        shown = self._shown()
        self.text.setPlainText(show_text(shown))
        self.text.verticalScrollBar().setValue(0)      # the newest, at the top
        self.status.setText(
            self.tr("{} entries.").format(len(shown)) if shown
            else self.tr("Nothing to show."))

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(copy_text(self._shown()))
        self.status.setText(self.tr("Copied, oldest entry first."))

    def _open_folder(self) -> None:
        self._logs_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._logs_dir)))
