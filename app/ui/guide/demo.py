"""The real Downloads and New download pages, filled with example data for the
guide. They are separate copies: they use their own temporary settings and an
empty history, never contact a website, and nothing in them is the person's."""

import shutil
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QObject, QRect, Qt, Signal
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import (
    QFormLayout, QFrame, QLabel, QMessageBox, QScrollArea, QVBoxLayout, QWidget)

from app.core.manager import Activity, DownloadManager
from app.core.models import (
    DownloadMode,
    DownloadRecord,
    DownloadRequest,
    FormatInfo,
    PlaylistEntry,
    PlaylistInfo,
    RecordState,
    VideoInfo,
)
from app.core.session import State
from app.engine.errors import ErrorKind
from app.engine.ytdlp import YtDlpEngine
from app.infra.paths import TOOLS_DIR
from app.infra.settings import Settings
from app.ui.download_area import DownloadArea
from app.ui.theme import COLORS
from app.ui.downloads_page import _SPEED, _TIME, DownloadsPage

DEMO_LINK = "https://www.youtube.com/watch?v=EXAMPLE"
DEMO_TITLE = "Example video title"
DEMO_PLAYLIST_LINK = "https://www.youtube.com/playlist?list=EXAMPLE"


class _NoHistory:
    """The demo list is never saved."""

    def load(self):
        return []

    def save(self, record) -> bool:
        return True

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class _DemoManager(DownloadManager):
    @staticmethod
    def file_missing(record) -> bool:
        return False                      # the example files aren't on disk


class _DemoController(QObject):
    changed = Signal()
    message = Signal(str)

    def __init__(self, manager) -> None:
        super().__init__()
        self.manager = manager


def _video_info() -> VideoInfo:
    def video(format_id, height, size):
        return FormatInfo(format_id, "mp4", height, 30, True, False, size,
                          width=height * 16 // 9, vcodec="avc1", acodec="none")
    audio = FormatInfo("140", "m4a", None, None, False, True, 3_600_000,
                       vcodec="none", acodec="mp4a")
    return VideoInfo("EXAMPLE", DEMO_TITLE, "Example channel", 225.0, "YouTube",
                     (video("137", 1080, 52_000_000), video("136", 720, 26_000_000),
                      video("135", 480, 14_000_000), video("134", 360, 9_000_000),
                      audio))


class DemoPages:
    """Builds the two pages and answers which widget a guide step points at."""

    def __init__(self) -> None:
        self._folder = Path(tempfile.mkdtemp(prefix="vd-guide-"))
        settings = Settings(self._folder / "settings.json")
        engine = YtDlpEngine(TOOLS_DIR)             # never asked to do anything
        manager = _DemoManager(engine, _NoHistory(), settings)
        self._fill_list(manager)
        self.downloads = DownloadsPage(_DemoController(manager))
        self.downloads.refresh()
        settings.last_source = "youtube"          # the page that gets the data
        self.new = DownloadArea(engine, settings)
        self._fill_new_download()
        self.playlist = DownloadArea(engine, settings)
        self._fill_playlist()
        self.link_area = DownloadArea(engine, settings)
        self.link_area.pages["youtube"].link_bar.link.setText(DEMO_PLAYLIST_LINK)
        self.popup = self._make_popup()
        self.nav: dict[str, QWidget] = {}          # the real sidebar buttons
        for page in (self.downloads, self.new, self.playlist, self.link_area,
                     self.popup):
            for widget in page.findChildren(QWidget):
                widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    # ----- the data -----

    def _fill_list(self, manager: DownloadManager) -> None:
        now = time.time()
        def request(name, mode=DownloadMode.VIDEO_AUDIO):
            return DownloadRequest(DEMO_LINK, self._folder, name, mode=mode)
        done = DownloadRecord(
            "youtube", "Example song", request("Example song"),
            state=RecordState.COMPLETE, id=1,
            file_path=self._folder / "Example song.mp4", size=48_000_000,
            created=now - 7200, finished=now - 3600)
        failed = DownloadRecord(
            "youtube", "Example private video", request("Example private video"),
            state=RecordState.ERROR, id=4, error_kind=ErrorKind.PRIVATE.name,
            created=now - 400)
        paused = DownloadRecord(
            "youtube", "Example interview", request("Example interview"), id=5,
            downloaded=12_000_000, total=60_000_000, created=now - 300)
        waiting = DownloadRecord(
            "youtube", "Example trailer", request("Example trailer"), id=3,
            queue_pos=1, created=now - 200)
        running = DownloadRecord(
            "youtube", "Example lecture", request("Example lecture"), id=2,
            downloaded=31_000_000, total=82_000_000, created=now - 100)
        manager.records = [running, waiting, paused, failed, done]   # newest first
        manager.active_id = 2
        manager.activity = Activity.DOWNLOADING
        manager.speed = 1_400_000.0
        manager.eta = 36
        manager.queue = [3]

    def _fill_new_download(self) -> None:
        """The page as it is after Get details: everything shown."""
        page = self.new.pages["youtube"]
        page.link_bar.link.setText(DEMO_LINK)
        page._session.info = _video_info()
        page._session.state = State.READY
        page._show_fetch_report(SimpleNamespace(
            cancelled=False, outcome=SimpleNamespace(error=None)))
        page.destination.folder.setText("D:\\Videos")
        page._update_view()

    def _make_popup(self) -> QFrame:
        """The question the app asks for a video that is in a playlist: the real
        message box with a title bar, shown as part of the page."""
        box = QMessageBox()
        box.setWindowFlags(Qt.WindowType.Widget)
        box.setText(box.tr(
            "This link is a video that is part of a playlist. What do you want?"))
        box.addButton(box.tr("This video only"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(box.tr("Show the playlist"), QMessageBox.ButtonRole.ActionRole)
        box.addButton(box.tr("Close"), QMessageBox.ButtonRole.RejectRole)
        frame = QFrame()
        frame.setObjectName("guidePopup")
        frame.setStyleSheet(
            f"QFrame#guidePopup {{ border: 1px solid {COLORS['border']}; }}")
        column = QVBoxLayout(frame)
        column.setContentsMargins(1, 1, 1, 1)
        column.setSpacing(0)
        title = QLabel(box.tr("Video or playlist"))
        title.setStyleSheet(
            f"background: {COLORS['field']}; padding: 8px 12px; border: none;")
        column.addWidget(title)
        column.addWidget(box)
        return frame

    def place_popup(self, stage: QWidget, shown: bool) -> None:
        """Show the question in the middle of the stage (or hide it)."""
        if self.popup.parentWidget() is not stage:
            self.popup.setParent(stage)
            self.popup.setWindowFlags(Qt.WindowType.Widget)
        self.popup.setVisible(shown)
        if shown:
            self.popup.adjustSize()
            self.popup.move((stage.width() - self.popup.width()) // 2,
                            (stage.height() - self.popup.height()) // 2)
            self.popup.raise_()

    def _fill_playlist(self) -> None:
        """The page after a playlist link was read: five videos, each with a
        different marker."""
        page = self.playlist.pages["youtube"]
        page.link_bar.link.setText(DEMO_PLAYLIST_LINK)
        entries = tuple(
            PlaylistEntry(n, f"ep{n}", f"Example episode {n}",
                          f"https://www.youtube.com/watch?v=ep{n}", 200.0 + n * 20)
            for n in range(1, 6))
        status = {"ep1": "done", "ep2": "list", "ep3": "elsewhere"}

        def video_status(url, folder, output=None):
            return status.get(url.rsplit("=", 1)[-1])

        page.video_status = video_status
        page.playlist_seen = lambda info: {"ep1", "ep2", "ep3", "ep4"}
        page._show_playlist(PlaylistInfo("EXAMPLE", "Example playlist", entries))
        page.playlist_panel.folder.setText("D:\\Videos")
        page._update_view()

    # ----- for the guide -----

    def screens(self) -> dict[str, QWidget]:
        return {"downloads": self.downloads, "new": self.new,
                "playlist": self.playlist, "question": self.link_area}

    # ----- what a step can point at -----
    # A target is a list of spots: (widget, rectangle inside it), or just the
    # widget when the whole of it is meant.

    def _row(self, record_id: int) -> list[tuple]:
        table = self.downloads.table
        row = self.downloads._row_of[record_id]
        view = table.viewport()
        rect = QRect(0, table.rowViewportPosition(row), view.width(),
                     table.rowHeight(row))
        return [(view, rect)]

    def _cells(self, record_id: int, *columns: int) -> list[tuple]:
        table = self.downloads.table
        row = self.downloads._row_of[record_id]
        rect = QRect()
        for column in columns:
            rect = rect.united(table.visualRect(table.model().index(row, column)))
        return [(table.viewport(), rect)]

    def _table_rows(self) -> list[tuple]:
        table = self.downloads.table
        rows = sum(table.rowHeight(r) for r in range(table.rowCount()))
        height = table.horizontalHeader().height() + rows + 4
        return [(table, QRect(0, 0, table.width(), min(height, table.height())))]

    def targets(self, key: str) -> list:
        """The spots a step points at (their union is the bright part)."""
        page = self.new.pages["youtube"]
        options = page.format_options
        form = options.layout()
        rows = self.downloads._rows

        def with_label(widget):
            label = form.labelForField(widget) if isinstance(
                form, QFormLayout) else None
            return [label, widget] if label is not None else [widget]

        table = {
            "new_button": [self.downloads.new_button],
            "source": [self.new.selector],
            "link": [page.link_bar],
            "type_quality": (with_label(options.type)
                             + [options.quality_label, options.quality]),
            "format": with_label(options.format),
            "save": [page.destination],
            "download": [page.download_button],
            "table_rows": self._table_rows,
            "row_running": lambda: self._row(2),
            "rows_queue": lambda: self._row(3) + self._row(5),
            "row_failed": lambda: self._row(4),
            "row_done": lambda: self._row(1),
            "run_details": lambda: [rows[2].name_cell.info],
            "run_bar": lambda: [rows[2].bar],
            "run_speed_time": lambda: self._cells(2, _SPEED, _TIME),
            "run_pause": lambda: [rows[2].second],
            "run_cancel": lambda: [rows[2].first],
            "queue_button": [self.downloads.queue_button],
            "wait_pause": lambda: [rows[3].second],
            "paused_resume": lambda: [rows[5].second],
            "err_link": lambda: [rows[4].error],
            "err_retry": lambda: [rows[4].second],
            "done_open": lambda: [rows[1].open],
            "done_delete": lambda: [rows[1].first],
            "done_folder": lambda: [rows[1].second],
            "filter": [self.downloads.filter_bar],
            "clear_button": [self.downloads.clear_button],
        }
        panel = self.playlist.pages["youtube"].playlist_panel
        panel_form = panel.form

        def panel_label(widget):
            label = panel_form.labelForField(widget)
            return [label, widget] if label is not None else [widget]

        table.update({
            "popup": [self.popup],
            "playlist_list": [panel.select_all, panel.select_none,
                              panel.select_new, panel.counter, panel.scroll],
            "playlist_options": (panel_label(panel.type)
                                 + [panel.quality_label, panel.quality]
                                 + panel_label(panel.format)),
            "row_more": lambda: [panel._row_widgets[2].more],
            "playlist_add": [panel.add_button],
        })
        found = self.nav.get(key) and [self.nav[key]] or table.get(key, [])
        return found() if callable(found) else found

    def reveal(self, spots: list, pointer: str) -> None:
        """Scroll the page so that the target is seen, and so that the bubble
        has room: below the target for "up", "ul" and "ur", above otherwise."""
        widgets = [s[0] if isinstance(s, tuple) else s for s in spots]
        widgets = [w for w in widgets if isinstance(w, QWidget)]
        if not widgets:
            return
        for area in (self.new, self.playlist, self.link_area):
            if not area.isAncestorOf(widgets[0]):
                continue
            area.layout().activate()
            self.playlist.pages["youtube"].playlist_panel.scroll.widget() \
                .layout().activate()
            scroll = area._scroll
            bar = scroll.verticalScrollBar()
            bar.setValue(0)                      # start from the top
            for widget in reversed(widgets):     # then only as far as needed
                scroll.ensureWidgetVisible(widget, 0, 20)
            if pointer in ("up", "ul", "ur") or pointer.startswith("up_"):
                inside = [w for w in widgets if area._stack.isAncestorOf(w)]
                if inside:              # (the source box is outside the stack)
                    top = min(w.mapTo(area._stack, QPoint(0, 0)).y() for w in inside)
                    bar.setValue(max(bar.value(), min(bar.maximum(), top - 24)))
            # The list of videos always shows its first videos.
            self.playlist.pages["youtube"].playlist_panel.scroll \
                .verticalScrollBar().setValue(0)

    def close(self) -> None:
        self.new.shutdown()
        self.playlist.shutdown()
        self.link_area.shutdown()
        self.downloads.deleteLater()
        self.new.deleteLater()
        self.playlist.deleteLater()
        self.link_area.deleteLater()
        self.popup.deleteLater()
        shutil.rmtree(self._folder, ignore_errors=True)
