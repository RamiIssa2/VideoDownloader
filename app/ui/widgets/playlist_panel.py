"""The playlist screen: options, a paged list of videos with tick boxes, and
"Add to downloads". The choices themselves live in core/playlist_view.py."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.filenames import sanitize_filename
from app.core.formatting import format_duration
from app.core.models import ConnectionMode, DownloadMode, PlaylistInfo
from app.core.naming import name_in_use
from app.core.playlist_view import (
    DEFAULT_QUALITY,
    QUALITIES,
    Marker,
    PlaylistChoice,
    PlaylistRow,
    minutes_text,
    planned_name,
)
from app.infra.settings import Settings
from app.ui.widgets.choice import Choice
from app.ui.widgets.common import plain_label
from app.ui.widgets.elided_label import ElidedLabel

LIST_HEIGHT = 360   # the list keeps this size for short and long playlists


class _RowWidget(QWidget):
    ticked = Signal(int, bool)
    renamed = Signal(int, str)

    def __init__(self, row: PlaylistRow, ticked: bool, name: str) -> None:
        super().__init__()
        entry = row.entry
        self._position = entry.position
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 4, 8, 4)
        outer.setSpacing(2)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.box = QCheckBox()
        self.box.setChecked(ticked)
        self.box.setEnabled(row.selectable)
        self.box.toggled.connect(self._on_toggled)
        line.addWidget(self.box)
        number = plain_label("muted")
        number.setText(f"{entry.position}.")
        number.setFixedWidth(34)
        line.addWidget(number)
        self.title = ElidedLabel(entry.title)
        self.title.setEnabled(row.selectable)
        self.title.clicked.connect(
            lambda: self.box.setChecked(not self.box.isChecked())
            if self.box.isEnabled() else None)
        line.addWidget(self.title, 1)
        if entry.duration_seconds:
            length = plain_label("muted")
            length.setText(format_duration(entry.duration_seconds))
            line.addWidget(length)
        if row.note:
            note = plain_label("warning" if row.marker is Marker.IN_LIST
                               or entry.unavailable else "muted")
            note.setText(row.note)
            line.addWidget(note)
        outer.addLayout(line)
        self.name = QLineEdit(name)
        self.name.setPlaceholderText(entry.title)
        self.name.editingFinished.connect(
            lambda: self.renamed.emit(self._position, self.name.text()))
        name_row = QHBoxLayout()
        name_row.setContentsMargins(70, 0, 0, 0)
        name_row.setSpacing(6)
        # Shown only when the list is numbered ("03 -").
        self.prefix = plain_label("muted")
        self.prefix.setVisible(False)
        name_row.addWidget(self.prefix)
        name_row.addWidget(self.name, 1)
        self._name_row = QWidget()
        self._name_row.setLayout(name_row)
        outer.addWidget(self._name_row)
        self._name_row.setVisible(ticked and row.selectable)

    def set_prefix(self, text: str) -> None:
        self.prefix.setText(text)
        self.prefix.setVisible(bool(text))

    def _on_toggled(self, on: bool) -> None:
        self._name_row.setVisible(on)
        self.ticked.emit(self._position, on)


class PlaylistPanel(QWidget):
    add_requested = Signal(object)   # a list of PlaylistItem

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self._settings = settings
        self._choice: PlaylistChoice | None = None
        self._row_widgets: list[_RowWidget] = []
        self._source_id = ""
        self._connection = ConnectionMode.SYSTEM_PROXY
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.title = plain_label("videoTitle")
        layout.addWidget(self.title)
        self.cut_note = plain_label("warning")
        layout.addWidget(self.cut_note)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(14)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.folder = QLineEdit()
        self.folder.setReadOnly(True)
        self.browse = QPushButton(self.tr("Browse"))
        browse_row = QHBoxLayout()
        browse_row.setSpacing(10)
        browse_row.addWidget(self.folder, 1)
        browse_row.addWidget(self.browse)
        form.addRow(self.tr("Save to"), browse_row)
        self.subfolder = QLineEdit()
        form.addRow(self.tr("Playlist folder"), self.subfolder)
        self.folder_note = plain_label("muted")
        form.addRow(self.folder_note)
        self.type = Choice()
        for mode, text in ((DownloadMode.VIDEO_AUDIO, self.tr("Video with audio")),
                           (DownloadMode.AUDIO_ONLY, self.tr("Audio only")),
                           (DownloadMode.VIDEO_ONLY, self.tr("Video without audio"))):
            self.type.addItem(text, mode.name)
        form.addRow(self.tr("Download type"), self.type)
        self.quality_label = plain_label()
        self.quality_label.setText(self.tr("Best quality up to"))
        self.quality = Choice()
        for value in QUALITIES:
            self.quality.addItem(f"{value}p", value)
        self.quality.setCurrentIndex(QUALITIES.index(DEFAULT_QUALITY))
        form.addRow(self.quality_label, self.quality)
        self.names = Choice()
        self.names.addItem(self.tr("Original title"), False)
        self.names.addItem(self.tr("01 - Original title (playlist order)"), True)
        form.addRow(self.tr("File names"), self.names)
        layout.addLayout(form)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.select_all = QPushButton(self.tr("Select all"))
        self.select_none = QPushButton(self.tr("Select none"))
        self.select_new = QPushButton(self.tr("Select new videos only"))
        for button in (self.select_all, self.select_none, self.select_new):
            button.setObjectName("quiet")
            bar.addWidget(button)
        bar.addStretch(1)
        self.counter = plain_label("muted")
        bar.addWidget(self.counter)
        layout.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("playlistList")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFixedHeight(LIST_HEIGHT)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._rows = QWidget()
        self._rows_layout = QVBoxLayout(self._rows)
        self._rows_layout.setContentsMargins(0, 0, 8, 0)
        self._rows_layout.setSpacing(0)
        self.scroll.setWidget(self._rows)
        layout.addWidget(self.scroll)

        pager = QHBoxLayout()
        self.previous = QPushButton(self.tr("‹ Previous"))
        self.next = QPushButton(self.tr("Next ›"))
        self.page_text = plain_label("muted")
        pager.addWidget(self.previous)
        pager.addWidget(self.page_text, 1)
        pager.addWidget(self.next)
        self.pager = QWidget()
        self.pager.setLayout(pager)
        pager.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.pager)

        self.time_note = plain_label("muted")
        layout.addWidget(self.time_note)
        self.add_button = QPushButton()
        self.add_button.setObjectName("primary")
        add_row = QHBoxLayout()
        add_row.addWidget(self.add_button)
        add_row.addStretch(1)
        layout.addLayout(add_row)
        self.message = plain_label("warning")
        layout.addWidget(self.message)

        self.browse.clicked.connect(lambda _checked=False: self._browse())
        self.subfolder.editingFinished.connect(self._folder_changed)
        # Also while typing (after a short pause), so the markers never lag.
        self._folder_timer = QTimer(self)
        self._folder_timer.setSingleShot(True)
        self._folder_timer.setInterval(350)
        self._folder_timer.timeout.connect(self._folder_changed)
        self.subfolder.textChanged.connect(lambda _t: self._folder_timer.start())
        self.names.currentIndexChanged.connect(lambda _i: self._naming_changed())
        self.type.currentIndexChanged.connect(self._type_changed)
        self.select_all.clicked.connect(lambda _c=False: self._select("all"))
        self.select_none.clicked.connect(lambda _c=False: self._select("none"))
        self.select_new.clicked.connect(lambda _c=False: self._select("new"))
        self.previous.clicked.connect(lambda _c=False: self._turn(-1))
        self.next.clicked.connect(lambda _c=False: self._turn(1))
        self.add_button.clicked.connect(lambda _c=False: self._add())
        self.reset()

    # ----- showing a playlist -----

    def reset(self) -> None:
        self._choice = None
        self._clear_rows()
        self.message.setText("")

    def show_playlist(
        self, info: PlaylistInfo, source_id: str, connection: ConnectionMode,
        video_status: Callable[[str, Path], str | None],
        seen: Callable[[PlaylistInfo], set[str] | None],
    ) -> None:
        self._source_id, self._connection = source_id, connection
        self._video_status = video_status
        self._info = info
        # The videos this playlist had when it was last read (None: first time).
        self._known = seen(info)
        self.folder.setText(str(self._settings.download_folder))
        self.subfolder.setText(sanitize_filename(info.title) or "Playlist")
        self.title.setText(self.tr("{} · {} videos").format(info.title, len(info.entries)))
        self.cut_note.setText(
            self.tr("Only the first {} videos are shown.").format(len(info.entries))
            if info.more_than_limit else "")
        self.cut_note.setVisible(info.more_than_limit)
        self.message.setText("")
        self._choice = None   # the markers below must not read the old list
        self._choice = PlaylistChoice(
            info, self._playlist_folder(), self._marker,
            self._settings.playlist_page_size)
        self._type_changed()
        self._render()

    def _playlist_folder(self) -> Path:
        name = sanitize_filename(self.subfolder.text()) or "Playlist"
        return Path(self.folder.text()) / name

    def _marker(self, entry, folder: Path) -> Marker | None:
        status = self._video_status(entry.url, folder)
        if status == "list":
            return Marker.IN_LIST
        if status == "done":
            return Marker.DOWNLOADED
        if name_in_use(folder, self._planned_name(entry)):
            return Marker.FILE
        if status == "elsewhere":
            return Marker.ELSEWHERE
        if (self._known is not None and entry.video_id
                and entry.video_id not in self._known):
            return Marker.NEW
        return None

    def _planned_name(self, entry) -> str:
        """The name this video would be saved under now (numbered if chosen,
        with a name changed by hand)."""
        title = self._choice.name_text(entry.position) if self._choice else entry.title
        return planned_name(entry.position, len(self._info.entries), title,
                            entry.video_id, bool(self.names.currentData()))

    # ----- changes -----

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Choose a download folder"), self.folder.text())
        if chosen:
            self.folder.setText(chosen)
            self._settings.download_folder = Path(chosen)
            self._folder_changed()

    def _folder_changed(self) -> None:
        self._folder_timer.stop()
        if self._choice is None:
            return
        name = sanitize_filename(self.subfolder.text()) or "Playlist"
        if self._choice.folder == Path(self.folder.text()) / name:
            return  # nothing changed; keep the scroll position
        self._choice.set_folder(self._playlist_folder())
        self._render()

    def _naming_changed(self) -> None:
        """Numbered or not changes which file names count as "File found"."""
        if self._choice is not None:
            self._choice.set_folder(self._playlist_folder())
        self._render()

    def _type_changed(self) -> None:
        audio = self.type.currentData() == DownloadMode.AUDIO_ONLY.name
        self.quality.setVisible(not audio)
        self.quality_label.setVisible(not audio)

    def _select(self, which: str) -> None:
        if self._choice is None:
            return
        {"all": self._choice.select_all, "none": self._choice.select_none,
         "new": self._choice.select_new}[which]()
        self._render()

    def _turn(self, step: int) -> None:
        if self._choice is not None:
            self._choice.go_to_page(self._choice.page + step)
            self._render()

    def _on_ticked(self, position: int, on: bool) -> None:
        if self._choice is not None:
            self._choice.tick(position, on)
            self._update()

    def _on_renamed(self, position: int, text: str) -> None:
        if self._choice is not None:
            self._choice.set_name(position, text)

    # ----- drawing -----

    def _update_prefixes(self) -> None:
        choice = self._choice
        numbered = bool(self.names.currentData())
        for widget in self._row_widgets:
            widget.set_prefix(
                f"{choice.number_text(widget.position)} -"
                if numbered and choice is not None else "")

    def _clear_rows(self) -> None:
        self._row_widgets = []
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def _render(self) -> None:
        choice = self._choice
        self._clear_rows()
        if choice is None:
            return
        for row in choice.page_rows():
            position = row.entry.position
            widget = _RowWidget(row, choice.is_ticked(position),
                                choice.name_text(position))
            widget.ticked.connect(self._on_ticked)
            widget.renamed.connect(self._on_renamed)
            widget.position = position
            self._row_widgets.append(widget)
            self._rows_layout.addWidget(widget)
        self._rows_layout.addStretch(1)
        self._update_prefixes()
        self.scroll.verticalScrollBar().setValue(0)
        folder = choice.folder
        self.folder_note.setText(
            self.tr("Continuing in the existing folder.") if folder.is_dir() else "")
        self.page_text.setText(choice.page_text())
        self.pager.setVisible(choice.page_count > 1)
        self.previous.setEnabled(choice.page > 0)
        self.next.setEnabled(choice.page < choice.page_count - 1)
        self._update()

    def _update(self) -> None:
        choice = self._choice
        if choice is None:
            return
        count = choice.selected_count
        self.counter.setText(choice.counter_text())
        self.add_button.setText(self.tr("Add {} videos to downloads").format(count)
                                if count != 1 else self.tr("Add 1 video to downloads"))
        self.add_button.setEnabled(count > 0)
        note = minutes_text(count, self._settings.gap_seconds)
        self.time_note.setText(note or "")
        self.time_note.setVisible(bool(note))

    # ----- adding -----

    def _add(self) -> None:
        choice = self._choice
        if choice is None or choice.selected_count == 0:
            return
        if not sanitize_filename(self.subfolder.text()):
            self.message.setText(self.tr("That folder name can't be used."))
            return
        mode = DownloadMode[self.type.currentData()]
        # Sites other than YouTube may have no audio-only file; then MP3 is
        # the only format whose name is known in advance.
        mp3 = self._settings.audio_mp3 or self._source_id != "youtube"
        items = choice.items(
            self._source_id, self._playlist_folder(), mode,
            self.quality.currentData(), mp3, self._connection,
            bool(self.names.currentData()))
        self.add_requested.emit(items)
