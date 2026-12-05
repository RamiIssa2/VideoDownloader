"""The "New download" screen: the Source dropdown and one page per source."""

from functools import partial

from PySide6.QtCore import QPoint, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.session import DownloadSession
from app.engine.ytdlp import YtDlpEngine
from app.infra.settings import Settings
from app.sites.base import Source
from app.sites.pages import PAGE_CLASSES
from app.sites.registry import SOURCES, get_source
from app.ui.download_flow import Stage
from app.ui.widgets.choice import Choice

_TIP_MILLISECONDS = 5000


def _new_session(engine: YtDlpEngine, source: Source) -> DownloadSession:
    return DownloadSession(
        engine, extra_args=source.ytdlp_args, source_id=source.id,
        quick_server_retry=source.server_retry_delays is None)


class DownloadArea(QWidget):
    back_requested = Signal()
    download_requested = Signal(object, object)  # the page, its StartRequest
    playlist_requested = Signal(object, object)  # the page, its PlaylistItems

    def __init__(self, engine: YtDlpEngine, settings: Settings) -> None:
        super().__init__()
        self._settings = settings
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(14)

        top = QHBoxLayout()
        top.setSpacing(12)
        self.back_button = QPushButton(self.tr("← Back"))
        self.back_button.setObjectName("quiet")
        self.back_button.clicked.connect(
            lambda _checked=False: self.back_requested.emit())
        top.addWidget(self.back_button)
        heading = QLabel(self.tr("New download"))
        heading.setObjectName("pageTitle")
        top.addWidget(heading)
        top.addStretch(1)
        layout.addLayout(top)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel(self.tr("Source")))
        self.selector = Choice()
        self.selector.setMinimumWidth(200)
        row.addWidget(self.selector)
        row.addStretch(1)
        layout.addLayout(row)

        # Only the shown page is in the layout's size: hidden widgets don't count,
        # so a tall page never leaves a scroll bar on a short one.
        self._stack = QWidget()
        self._stack_layout = QVBoxLayout(self._stack)
        self._stack_layout.setContentsMargins(0, 0, 14, 0)
        # If the page is taller than the window, it scrolls instead of squeezing.
        scroll = QScrollArea()
        self._scroll = scroll
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        # Space on the right, so nothing touches the scroll bar.
        scroll.setWidget(self._stack)
        layout.addWidget(scroll, 1)

        self.pages = {}
        for source in SOURCES:
            # Each page has its own session, so it keeps its own contents.
            page = PAGE_CLASSES[source.id](
                source, partial(_new_session, engine, source), settings)
            page.lock_changed.connect(self._update_lock)
            page.switch_requested.connect(self._switch_with_link)
            page.tip_requested.connect(self._show_tip)
            page.download_requested.connect(
                lambda start, page=page:
                    self.download_requested.emit(page, start))
            page.playlist_requested.connect(
                lambda items, page=page:
                    self.playlist_requested.emit(page, items))
            self.pages[source.id] = page
            self._stack_layout.addWidget(page)
            page.setVisible(False)
            self.selector.addItem(source.name, source.id)

        # Floating pointer under the dropdown, drawn above the page.
        self.tip = QLabel(self)
        self.tip.setObjectName("tip")
        self.tip.setVisible(False)
        self._tip_timer = QTimer(self)
        self._tip_timer.setSingleShot(True)
        self._tip_timer.timeout.connect(self.tip.hide)

        start = get_source(settings.last_source).id
        self.selector.setCurrentIndex([s.id for s in SOURCES].index(start))
        self.selector.currentIndexChanged.connect(self._on_source_changed)
        self._show_source(start)

    def _current_page(self):
        return self.pages[self.selector.currentData()]

    def open(self) -> None:
        """The screen is about to be shown."""
        page = self._current_page()
        page.activated()
        if page.stage is Stage.LINK:
            # Nothing to scroll to: show the top (the link), not an old position.
            self._scroll.verticalScrollBar().setValue(0)

    def _show_source(self, source_id: str) -> None:
        page = self.pages[source_id]
        for other in self.pages.values():
            other.setVisible(other is page)
        # Each source starts at the top, not where the other one was scrolled.
        self._scroll.verticalScrollBar().setValue(0)
        QTimer.singleShot(0, lambda: self._scroll.verticalScrollBar().setValue(0))
        page.activated()
        self._update_lock()

    def _on_source_changed(self) -> None:
        source_id = self.selector.currentData()
        self.tip.hide()
        self._settings.last_source = source_id
        self._show_source(source_id)

    def _update_lock(self) -> None:
        # May run while pages are still being created.
        if self.selector.currentData() in getattr(self, "pages", {}):
            self.selector.setEnabled(not self._current_page().locked)

    def _switch_with_link(self, source_id: str, link: str) -> None:
        old_page = self._current_page()
        # Set the link first, so selecting the source can apply its preferences.
        self.pages[source_id].set_link(link)
        old_page.set_link("")
        self.selector.setCurrentIndex(
            [s.id for s in SOURCES].index(source_id))

    def _show_tip(self, source_id: str) -> None:
        self.tip.setText(self.tr("▲ Switch the source to {} here")
                         .format(get_source(source_id).name))
        self.tip.adjustSize()
        below = self.selector.mapTo(self, QPoint(0, self.selector.height() + 6))
        self.tip.move(below)
        self.tip.show()
        self.tip.raise_()
        self._tip_timer.start(_TIP_MILLISECONDS)

    # ----- closing -----

    def shutdown(self) -> None:
        for page in self.pages.values():
            page.shutdown()
