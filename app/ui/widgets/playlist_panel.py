"""The playlist screen: options, a paged list of videos with tick boxes, and
"Add to downloads". The choices themselves live in core/playlist_view.py."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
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
from app.core.output import LABELS, default_for, formats_for, note, valid_for
from app.core.models import ConnectionMode, DownloadMode, PlaylistInfo, VideoInfo
from app.core.naming import name_in_use
from app.core.output import extension
from app.core.messages import error_text
from app.core.playlist_view import (
    BEST,
    DEFAULT_QUALITY,
    QUALITIES,
    Marker,
    PlaylistChoice,
    PlaylistRow,
    clashing,
    minutes_text,
    planned_name,
    resolve_clashes,
)
from app.core.selection import available_modes, qualities
from app.engine.errors import ErrorKind
from app.infra.settings import Settings
from app.ui.dialogs import ChoiceDialog
from app.ui.widgets.choice import Choice
from app.ui.widgets.folder_box import FolderBox
from app.ui.widgets.common import plain_label
from app.ui.widgets.elided_label import ElidedLabel

# Problems of one video: it is unticked, and other reads go on.
_VIDEO_PROBLEMS = (ErrorKind.AGE_RESTRICTED, ErrorKind.PRIVATE, ErrorKind.MEMBERS_ONLY,
                   ErrorKind.UNAVAILABLE)

LIST_HEIGHT = 360   # the list keeps this size for short and long playlists

_MODE_TEXT = {
    DownloadMode.VIDEO_AUDIO: "Video with audio",
    DownloadMode.AUDIO_ONLY: "Audio only",
    DownloadMode.VIDEO_ONLY: "Video without audio",
}


def plain_label_text(text: str) -> QLabel:
    label = plain_label()
    label.setText(text)
    return label


@dataclass
class RowState:
    """What a row shows besides the video itself: set by the panel."""
    expanded: bool = False
    mode: DownloadMode | None = None      # the video's own type (None: the list's)
    cap: int | None = None                # its own quality limit; BEST; None
    output: str | None = None             # its own format (None: the list's)
    info: VideoInfo | None = None         # details the person asked to read
    info_text: str = ""
    status: str = ""                      # "Reading in 3 s...", an error...
    status_kind: str = ""                 # "", "wait", "read" or "error"


class _RowWidget(QWidget):
    ticked = Signal(int, bool)
    renamed = Signal(int, str)
    expanded_changed = Signal(int, bool)
    mode_picked = Signal(int, object)     # a DownloadMode, or None for the list's
    cap_picked = Signal(int, object)      # a height, BEST, or None
    output_picked = Signal(int, object)   # a format, or None for the list's
    read_clicked = Signal(int)
    read_cancelled = Signal(int)

    def __init__(self, row: PlaylistRow, ticked: bool, name: str,
                 state: RowState, list_mode: DownloadMode) -> None:
        super().__init__()
        entry = row.entry
        self._position = entry.position
        self.position = entry.position
        self._state = state
        self._list_mode = list_mode
        self._selectable = row.selectable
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
            # Right after the title, and never cut off.
            self.title.set_suffix(f"({format_duration(entry.duration_seconds)})")
        outer.addLayout(line)
        if row.note:
            # Under the title, so a long note never pushes the row wider.
            note = plain_label("warning" if row.marker is Marker.IN_LIST
                               or entry.unavailable else "muted")
            note.setText(row.note)
            note_row = QHBoxLayout()
            note_row.setContentsMargins(70, 0, 0, 0)
            note_row.addWidget(note, 1)
            outer.addLayout(note_row)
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
        # What was read about the video stays visible when the options are closed.
        self.info_label = plain_label("muted")
        self.info_label.setWordWrap(True)
        info_row = QHBoxLayout()
        info_row.setContentsMargins(70, 0, 0, 0)
        info_row.addWidget(self.info_label, 1)
        self._info_row = QWidget()
        self._info_row.setLayout(info_row)
        outer.addWidget(self._info_row)

        # More options: closed by default.
        self.more = QPushButton()
        self.more.setObjectName("moreLink")
        self.more.setCursor(Qt.CursorShape.PointingHandCursor)
        self.more.clicked.connect(lambda _c=False: self._toggle_more())
        more_row = QHBoxLayout()
        more_row.setContentsMargins(70, 0, 0, 0)
        more_row.addWidget(self.more)
        more_row.addStretch(1)
        self._more_row = QWidget()
        self._more_row.setLayout(more_row)
        outer.addWidget(self._more_row)

        self._options = QWidget()
        options = QVBoxLayout(self._options)
        options.setContentsMargins(70, 0, 0, 4)
        options.setSpacing(4)
        # A grid keeps the dropdowns of the two lines under each other.
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        grid.addWidget(plain_label_text(self.tr("Type")), 0, 0)
        self.mode_box = Choice()
        grid.addWidget(self.mode_box, 0, 1)
        self.cap_label = plain_label_text(self.tr("Quality"))
        grid.addWidget(self.cap_label, 0, 2)
        self.cap_box = Choice()
        grid.addWidget(self.cap_box, 0, 3)
        grid.addWidget(plain_label_text(self.tr("Format")), 1, 0)
        self.output_box = Choice()
        grid.addWidget(self.output_box, 1, 1)
        links = QHBoxLayout()
        links.setSpacing(8)
        self.read_link = QPushButton()
        self.read_link.setObjectName("quiet")
        self.read_link.clicked.connect(
            lambda _c=False: self.read_clicked.emit(self._position))
        links.addWidget(self.read_link)
        self.cancel_link = QPushButton(self.tr("Cancel"))
        self.cancel_link.setObjectName("quiet")
        self.cancel_link.clicked.connect(
            lambda _c=False: self.read_cancelled.emit(self._position))
        links.addWidget(self.cancel_link)
        links.addStretch(1)
        grid.addLayout(links, 1, 2, 1, 2)
        grid.setColumnStretch(4, 1)
        controls = grid
        options.addLayout(controls)
        self.status_label = plain_label("muted")
        options.addWidget(self.status_label)
        outer.addWidget(self._options)

        self._fill_modes()
        self._fill_caps()
        self._fill_outputs()
        self.output_box.currentIndexChanged.connect(
            lambda _i: self._output_changed())
        self.mode_box.currentIndexChanged.connect(lambda _i: self._mode_changed())
        self.cap_box.currentIndexChanged.connect(lambda _i: self._cap_changed())
        self._apply_state()
        self._show_parts()

    # ----- parts -----

    def _show_parts(self) -> None:
        on = self.box.isChecked() and self._selectable
        self._name_row.setVisible(on)
        self._more_row.setVisible(on)
        self._info_row.setVisible(on and bool(self._state.info_text))
        self._options.setVisible(on and self._state.expanded)
        self.more.setText(self.tr("▾ Fewer options") if self._state.expanded
                          else self.tr("▸ More options"))

    def _toggle_more(self) -> None:
        self._state.expanded = not self._state.expanded
        self._show_parts()
        self.expanded_changed.emit(self._position, self._state.expanded)

    def set_prefix(self, text: str) -> None:
        self.prefix.setText(text)
        self.prefix.setVisible(bool(text))

    def _on_toggled(self, on: bool) -> None:
        self._show_parts()
        self.ticked.emit(self._position, on)

    def set_ticked(self, on: bool) -> None:
        self.box.setChecked(on)

    # ----- the dropdowns -----

    def _effective_mode(self) -> DownloadMode:
        return self._state.mode or self._list_mode

    def _fill_modes(self) -> None:
        state = self._state
        modes = (DownloadMode.VIDEO_AUDIO, DownloadMode.AUDIO_ONLY,
                 DownloadMode.VIDEO_ONLY)
        if state.info is not None:
            offered = available_modes(state.info)
            modes = tuple(m for m in modes if m in offered)
        self.mode_box.blockSignals(True)
        self.mode_box.clear()
        self.mode_box.addItem(self.tr("Same as list"), None)
        for mode in modes:
            self.mode_box.addItem(_MODE_TEXT[mode], mode.name)
        self._select(self.mode_box, None if state.mode is None else state.mode.name)
        self.mode_box.blockSignals(False)

    def _fill_caps(self) -> None:
        state = self._state
        self.cap_box.blockSignals(True)
        self.cap_box.clear()
        self.cap_box.addItem(self.tr("Same as list"), None)
        if state.info is not None:
            heights = qualities(state.info, self._effective_mode())
            if heights:
                self.cap_box.addItem(
                    self.tr("Best available ({}p)").format(heights[0]), BEST)
            for height in heights:
                self.cap_box.addItem(f"{height}p", height)
            # Nothing to choose from when the site gave no heights.
            self.cap_box.setEnabled(bool(heights))
        else:
            self.cap_box.setEnabled(True)
            for height in QUALITIES:
                self.cap_box.addItem(self.tr("Up to {}p").format(height), height)
        self._select(self.cap_box, state.cap)
        self.cap_box.blockSignals(False)
        self._show_cap()

    def _fill_outputs(self) -> None:
        state = self._state
        mode = self._effective_mode()
        self.output_box.blockSignals(True)
        self.output_box.clear()
        # Another type than the list's has no list format to follow.
        self.output_box.addItem(
            self.tr("Same as list") if mode is self._list_mode
            else self.tr("Default"), None)
        for kind in formats_for(mode):
            self.output_box.addItem(LABELS[kind], kind)
        self._select(self.output_box, state.output)
        self.output_box.blockSignals(False)

    @staticmethod
    def _select(box: Choice, data) -> None:
        index = box.findData(data)
        box.setCurrentIndex(max(0, index))

    def _show_cap(self) -> None:
        audio = self._effective_mode() is DownloadMode.AUDIO_ONLY
        self.cap_box.setVisible(not audio)
        self.cap_label.setVisible(not audio)

    def _mode_changed(self) -> None:
        name = self.mode_box.currentData()
        self._state.mode = None if name is None else DownloadMode[name]
        self._state.cap = None      # the heights may differ for another type
        self._state.output = None   # and so may the formats
        self._fill_caps()
        self._fill_outputs()
        self.mode_picked.emit(self._position, self._state.mode)

    def _cap_changed(self) -> None:
        self._state.cap = self.cap_box.currentData()
        self.cap_picked.emit(self._position, self._state.cap)

    def _output_changed(self) -> None:
        self._state.output = self.output_box.currentData()
        self.output_picked.emit(self._position, self._state.output)

    def set_list_mode(self, mode: DownloadMode) -> None:
        """The list's type changed: videos on "Same as list" follow it."""
        self._list_mode = mode
        self._show_cap()
        self._fill_outputs()
        if self._state.info is not None and self._state.mode is None:
            self._fill_caps()

    # ----- what was read -----

    def set_state(self, state: RowState) -> None:
        self._state = state
        self._fill_modes()
        self._fill_caps()
        self._fill_outputs()
        self._apply_state()
        self._show_parts()

    def set_info_text(self, text: str) -> None:
        self._state.info_text = text
        self.info_label.setText(text)
        self._show_parts()

    def _apply_state(self) -> None:
        state = self._state
        waiting, reading = state.status_kind == "wait", state.status_kind == "read"
        self.read_link.setVisible(not (waiting or reading))
        self.read_link.setText(
            self.tr("Read again") if state.info is not None
            else self.tr("Read exact qualities and size"))
        self.cancel_link.setVisible(waiting)
        self.status_label.setText(state.status)
        self.status_label.setObjectName(
            "warning" if state.status_kind == "error" else "muted")
        style = self.status_label.style()
        style.unpolish(self.status_label)     # pick up the changed name
        style.polish(self.status_label)
        self.status_label.setVisible(bool(state.status))
        self.info_label.setText(state.info_text)


class PlaylistPanel(QWidget):
    add_requested = Signal(object)   # a list of PlaylistItem

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self._settings = settings
        self._choice: PlaylistChoice | None = None
        self._row_widgets: list[_RowWidget] = []
        self._expanded: set[int] = set()              # rows with options open
        self._status: dict[int, tuple[str, str]] = {}  # position -> text, kind
        self._reader = None
        self._generation = 0          # changes with each playlist shown
        self._requested: dict[int, int] = {}          # position -> generation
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
        self.form = form                  # the guide points at its rows
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(14)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.folder = FolderBox()
        self.folder.picked.connect(lambda _f: self._folder_changed())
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
        self.format = Choice()
        form.addRow(self.tr("Format"), self.format)
        self.format_note = plain_label("muted")
        self.format_note.setWordWrap(True)
        form.addRow(self.format_note)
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
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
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
        self.format.currentIndexChanged.connect(lambda _i: self._format_changed())
        self.quality.currentIndexChanged.connect(lambda _i: self._refresh_infos())
        self.select_all.clicked.connect(lambda _c=False: self._select("all"))
        self.select_none.clicked.connect(lambda _c=False: self._select("none"))
        self.select_new.clicked.connect(lambda _c=False: self._select("new"))
        self.previous.clicked.connect(lambda _c=False: self._turn(-1))
        self.next.clicked.connect(lambda _c=False: self._turn(1))
        self.add_button.clicked.connect(lambda _c=False: self._add())
        self._fill_formats()
        self.reset()

    # ----- showing a playlist -----

    def attach_reader(self, reader) -> None:
        """The DetailsReader that reads single videos for "Read exact qualities
        and size"."""
        self._reader = reader
        reader.waiting.connect(self._on_waiting)
        reader.started.connect(self._on_started)
        reader.result.connect(self._on_result)
        reader.cancelled.connect(self._on_cancelled)

    def _forget_reads(self) -> None:
        self._generation += 1
        self._expanded.clear()
        self._status.clear()
        self._requested.clear()
        if self._reader is not None:
            self._reader.cancel_all()

    def reset(self) -> None:
        self._forget_reads()
        self._choice = None
        self._clear_rows()
        self.message.setText("")

    def show_playlist(
        self, info: PlaylistInfo, source_id: str, connection: ConnectionMode,
        video_status: Callable[[str, Path, str | None], str | None],
        seen: Callable[[PlaylistInfo], set[str] | None],
    ) -> None:
        self._forget_reads()
        self._clear_rows()
        self._source_id, self._connection = source_id, connection
        self._video_status = video_status
        self._info = info
        # The videos this playlist had when it was last read (None: first time).
        self._known = seen(info)
        self.folder.set_recent(self._settings.existing_recent_folders())
        self.folder.setText(str(self._settings.folder_for(source_id)))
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
        output = self._entry_output(entry)
        status = self._video_status(entry.url, folder, output)
        if status == "list":
            return Marker.IN_LIST
        if status == "done":
            return Marker.DOWNLOADED
        if name_in_use(folder, self._planned_name(entry), extension(output)):
            return Marker.FILE
        if status == "elsewhere":
            return Marker.ELSEWHERE
        if (self._known is not None and entry.video_id
                and entry.video_id not in self._known):
            return Marker.NEW
        return None

    def _output_choices(self) -> tuple[str, str]:
        """The list's format and the audio default, as the videos use them.
        Sites other than YouTube may have no audio-only file; then MP3 is the
        only audio format whose name is known in advance."""
        output = self._list_output()
        audio_default = self._settings.audio_format
        if self._source_id != "youtube" and audio_default == "original":
            audio_default = "mp3"
            if (self._list_mode() is DownloadMode.AUDIO_ONLY
                    and output == "original"):
                output = "mp3"
        return output, audio_default

    def _entry_output(self, entry) -> str:
        """The format this video would be saved as with the current choices."""
        output, audio_default = self._output_choices()
        if self._choice is None:
            return output
        return self._choice.effective_output(
            entry.position, self._list_mode(), output, audio_default)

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
            self._settings.add_recent_folder(Path(chosen))
            self.folder.set_recent(self._settings.existing_recent_folders())
            self.folder.setText(chosen)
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

    def _list_mode(self) -> DownloadMode:
        return DownloadMode[self.type.currentData()]

    def _list_cap(self) -> int | None:
        return None if self._list_mode() is DownloadMode.AUDIO_ONLY \
            else self.quality.currentData()

    def _list_output(self) -> str:
        return self.format.currentData() or "original"

    def _fill_formats(self) -> None:
        """The formats for the list's type: the one chosen before if it still
        suits, else the default from the settings."""
        mode = self._list_mode()
        previous = self.format.currentData()
        kept = (previous if previous in formats_for(mode)
                else default_for(mode, self._settings.audio_format)
                if mode is DownloadMode.AUDIO_ONLY
                else valid_for(mode, self._settings.video_format))
        self.format.blockSignals(True)
        self.format.clear()
        for kind in formats_for(mode):
            self.format.addItem(LABELS[kind], kind)
        self.format.setCurrentIndex(self.format.findData(kept))
        self.format.blockSignals(False)
        self._show_format_note()

    def _show_format_note(self) -> None:
        text = note(self._list_mode(), self._list_output())
        self.format_note.setText(text)
        self.format_note.setVisible(bool(text))

    def _format_changed(self) -> None:
        self._show_format_note()
        self._markers_changed()

    def _markers_changed(self) -> None:
        """The format decides which files count as the same: look again."""
        if self._choice is not None:
            self._choice.set_folder(self._playlist_folder())
            self._render()

    def _type_changed(self) -> None:
        audio = self.type.currentData() == DownloadMode.AUDIO_ONLY.name
        self.quality.setVisible(not audio)
        self.quality_label.setVisible(not audio)
        self._fill_formats()
        for widget in self._row_widgets:
            widget.set_list_mode(self._list_mode())
        self._refresh_infos()
        self._markers_changed()

    def _refresh_infos(self) -> None:
        """The size line of each row depends on the list's type and quality."""
        if self._choice is None:
            return
        for widget in self._row_widgets:
            widget.set_info_text(self._describe(widget.position))

    # ----- one video's options and "Read exact qualities and size" -----

    def _row_state(self, position: int) -> RowState:
        choice = self._choice
        status, kind = self._status.get(position, ("", ""))
        return RowState(
            expanded=position in self._expanded,
            mode=choice.mode_of(position), cap=choice.cap_of(position),
            output=choice.output_of(position),
            info=choice.details_of(position),
            info_text=self._describe(position),
            status=status, status_kind=kind)

    def _on_expanded(self, position: int, open_: bool) -> None:
        (self._expanded.add if open_ else self._expanded.discard)(position)

    def _on_mode_picked(self, position: int, mode) -> None:
        if self._choice is not None:
            self._choice.set_mode(position, mode)
            self._choice.set_cap(position, None)   # the heights may differ
            self._choice.set_output(position, None)   # and so may the formats
            self._refresh_infos()

    def _describe(self, position: int) -> str:
        output, audio_default = self._output_choices()
        return self._choice.describe(position, self._list_mode(), self._list_cap(),
                                     output, audio_default)

    def _on_output_picked(self, position: int, output) -> None:
        if self._choice is not None:
            self._choice.set_output(position, output)
            self._refresh_infos()

    def _on_cap_picked(self, position: int, cap) -> None:
        if self._choice is not None:
            self._choice.set_cap(position, cap)
            self._refresh_infos()

    def _widget_for(self, position: int) -> "_RowWidget | None":
        return next((w for w in self._row_widgets if w.position == position), None)

    def _show_status(self, position: int, text: str, kind: str) -> None:
        if text:
            self._status[position] = (text, kind)
        else:
            self._status.pop(position, None)
        widget = self._widget_for(position)
        if widget is not None and self._choice is not None:
            widget.set_state(self._row_state(position))

    def _on_read_clicked(self, position: int) -> None:
        if self._reader is None or self._choice is None:
            return
        entry = self._choice.rows[position - 1].entry
        self._requested[position] = self._generation
        self._show_status(position, self.tr("Waiting..."), "wait")
        self._reader.request(position, entry.url, self._connection)

    def _on_read_cancelled(self, position: int) -> None:
        if self._reader is not None:
            self._reader.cancel(position)

    def _on_cancelled(self, position: int) -> None:
        self._requested.pop(position, None)
        self._show_status(position, "", "")

    def _current(self, position: int) -> bool:
        return self._requested.get(position) == self._generation

    def _on_waiting(self, position: int, seconds: int) -> None:
        if self._current(position) and seconds > 0:
            self._show_status(
                position, self.tr("Reading in {} s...").format(seconds), "wait")

    def _on_started(self, position: int) -> None:
        if self._current(position):
            self._show_status(position, self.tr("Reading..."), "read")

    def _on_result(self, position: int, outcome) -> None:
        if self._reader is not None:
            self._reader.done(position)
        if not self._current(position) or self._choice is None:
            return
        self._requested.pop(position, None)
        if isinstance(outcome, VideoInfo):
            self._choice.set_details(position, outcome)
            self._show_status(position, "", "")
            return
        kind = outcome.kind
        text = error_text(kind, outcome.detail, self._connection)[0]
        if kind in _VIDEO_PROBLEMS:
            # Only this video: it can't be downloaded, so it is unticked.
            self._choice.tick(position, False)
            widget = self._widget_for(position)
            if widget is not None:
                widget.set_ticked(False)
            self._update()
            text += " " + self.tr("It was unticked.")
        else:
            # A problem with the website or the connection: stop reading more.
            if self._reader is not None:
                self._reader.cancel_all()
            text += " " + self.tr("The other waiting reads were cancelled.")
        self._show_status(position, text, "error")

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
                                choice.name_text(position),
                                self._row_state(position), self._list_mode())
            widget.ticked.connect(self._on_ticked)
            widget.renamed.connect(self._on_renamed)
            widget.expanded_changed.connect(self._on_expanded)
            widget.mode_picked.connect(self._on_mode_picked)
            widget.cap_picked.connect(self._on_cap_picked)
            widget.output_picked.connect(self._on_output_picked)
            widget.read_clicked.connect(self._on_read_clicked)
            widget.read_cancelled.connect(self._on_read_cancelled)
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

    def _ask_clash(self, clashes: int, total: int) -> str | None:
        """Rename, overwrite or skip the videos that already exist; None to
        cancel."""
        dialog = ChoiceDialog(
            self.window(), self.tr("Files already exist"),
            self.tr("{} of the {} videos already exist in this folder with the "
                    "same name and format.").format(clashes, total),
            self.tr("Rename keeps the old files and adds a number, such as "
                    "(1), to the new names. Overwrite replaces an old file only "
                    "after the new one is complete. Skip leaves out the videos "
                    "that already exist."),
            [("rename", self.tr("Rename")), ("overwrite", self.tr("Overwrite")),
             ("skip", self.tr("Skip those"))])
        dialog.exec()
        return dialog.choice

    def _add(self) -> None:
        choice = self._choice
        if choice is None or choice.selected_count == 0:
            return
        if not sanitize_filename(self.subfolder.text()):
            self.message.setText(self.tr("That folder name can't be used."))
            return
        if self._reader is not None:
            self._reader.cancel_all()
        mode = DownloadMode[self.type.currentData()]
        output, audio_default = self._output_choices()
        items = choice.items(
            self._source_id, self._playlist_folder(), mode,
            self.quality.currentData(), output, self._connection,
            bool(self.names.currentData()), audio_default)
        clash = clashing(items)
        if clash:
            answer = self._ask_clash(len(clash), len(items))
            if answer is None:
                return                      # Close: nothing is added
            items = resolve_clashes(items, answer)
            if not items:
                self.message.setText(self.tr("Nothing left to add."))
                return
        self._settings.remember_folder(self._source_id, Path(self.folder.text()))
        self.add_requested.emit(items)
