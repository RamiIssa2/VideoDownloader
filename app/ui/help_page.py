"""The Help page: short sections with quick links, and a button that shows the
first-run guide again."""

import html

from PySide6.QtCore import QPoint, QEvent, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton, QScrollArea,
    QVBoxLayout, QWidget)

from app import i18n
from app.ui.help_content import HELP
from app.ui.widgets.page_header import PageHeader, add_section


def _paragraphs(text: str) -> str:
    return "".join(f"<p>{html.escape(p)}</p>" for p in text.split("\n\n"))


class HelpPage(QWidget):
    guide_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.guide_button = QPushButton(self.tr("Show the guide again"))
        self.guide_button.clicked.connect(lambda _c=False: self.guide_requested.emit())
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        page.addWidget(PageHeader(self.tr("Help"), self.guide_button))
        outer = QHBoxLayout()
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        page.addLayout(outer, 1)
        self.nav = QListWidget()
        self.nav.setObjectName("sectionNav")
        self.nav.setFixedWidth(190)
        self.nav.setFrameShape(QFrame.Shape.NoFrame)
        self.nav.setWordWrap(True)            # a long title continues on a new line
        self.nav.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.nav)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        content = QWidget()
        self.scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(28, 6, 28, 24)
        layout.setSpacing(6)

        self._titles: list[QLabel] = []
        for title, text in HELP:
            label, body_layout = add_section(layout, self.tr(title),
                                             first=not self._titles,
                                             indent_right=i18n.text_is_rtl())
            body = QLabel(_paragraphs(self.tr(text)))
            body.setTextFormat(Qt.TextFormat.RichText)
            body.setWordWrap(True)
            body_layout.addWidget(body)
            self._titles.append(label)
            self._body_end = body
            self.nav.addItem(self.tr(title))
        # Room below the last section so that every title can reach the top.
        self._tail = QWidget()
        layout.addWidget(self._tail)
        # A stretch takes any extra height. For a moment after a warning
        # closes the page is taller than its new layout; without this the
        # extra height was shared among the rows (they spread, then came back).
        layout.addStretch(1)
        self._content = content
        self._bottom_margin = layout.contentsMargins().bottom()
        content.installEventFilter(self)
        self.nav.currentRowChanged.connect(self._go_to)
        self.scroll.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.nav.setCurrentRow(0)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's name)
        if watched is self._content and event.type() in (
                QEvent.Type.LayoutRequest, QEvent.Type.Resize):
            QTimer.singleShot(0, self._fit_tail)
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit_tail)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().showEvent(event)
        self._fit_nav()
        QTimer.singleShot(0, self._fit_tail)

    def _fit_nav(self) -> None:
        """Give every title the height of its lines (Qt would keep one line)."""
        self.nav.ensurePolished()
        metrics = QFontMetrics(self.nav.font())
        # The list is 190 wide: minus its padding (8 each side), the item's
        # padding (12 each side) and a little room.
        width = self.nav.width() - 16 - 24 - 8
        for row in range(self.nav.count()):
            item = self.nav.item(row)
            lines = metrics.boundingRect(
                0, 0, width, 10000, Qt.TextFlag.TextWordWrap, item.text()).height()
            item.setSizeHint(QSize(self.nav.width() - 16, lines + 18))

    def _fit_tail(self) -> None:
        last = self._titles[-1]
        end = self._body_end.mapTo(self._content, QPoint(0, self._body_end.height())).y()
        used = end + self._bottom_margin - last.y()
        wanted = max(0, self.scroll.viewport().height() - used)
        if wanted != self._tail.height():
            self._tail.setFixedHeight(wanted)

    def _scrolled(self, value: int) -> None:
        current = 0
        for index, label in enumerate(self._titles):
            if label.y() <= value + 40:
                current = index
        if self.nav.currentRow() != current:
            self.nav.blockSignals(True)
            self.nav.setCurrentRow(current)
            self.nav.blockSignals(False)

    def _go_to(self, row: int) -> None:
        if 0 <= row < len(self._titles):
            self.scroll.verticalScrollBar().setValue(self._titles[row].y())
