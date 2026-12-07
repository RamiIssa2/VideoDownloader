"""Behavior shared by every "New download" page.

A page subclasses DownloadFlowPage and arranges the widgets in build_layout(), so
its layout and options can change without touching other pages. This file holds
the stages (link -> details -> file name check). The page then hands its session
to the Downloads list, which does the downloading. It talks to the
DownloadSession, never to yt-dlp directly.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from PySide6.QtCore import Signal, Slot
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core.filenames import sanitize_filename
from app.core.formatting import describe_video
from app.core.messages import error_text
from app.core.models import DownloadMode, PlaylistInfo
from app.core.naming import name_in_use, numbered_name
from app.core.session import DownloadSession, OutcomeKind, State
from app.infra.settings import Settings
from app.sites.base import Source
from app.engine.errors import ErrorKind
from app.sites.registry import get_source, source_for
from app.sites.youtube.rules import LinkKind, link_kind, unsupported_list
from app.ui.job_runner import JobRunner
from app.ui.widgets.advanced_settings import AdvancedSettings
from app.ui.widgets.common import plain_label
from app.ui.widgets.destination import DestinationForm
from app.ui.widgets.format_options import FormatOptions
from app.ui.details_reader import DetailsReader
from app.ui.widgets.link_bar import LinkBar
from app.ui.widgets.playlist_panel import PlaylistPanel
from app.ui.widgets.progress_panel import ProgressPanel
from app.ui.widgets.short_warning import ShortWarning


class Stage(Enum):
    LINK = 1          # link and Get details only
    OPTIONS = 2       # details shown; choose where and how to save
    PLAYLIST = 3      # the link was a playlist; choose its videos


@dataclass(frozen=True)
class StartRequest:
    """What a page hands to the Downloads list."""

    session: DownloadSession      # holds the details already read
    folder: Path
    name: str | None
    mode: DownloadMode
    max_quality: int | None
    overwrite: bool = False


class DownloadFlowPage(QWidget):
    lock_changed = Signal()               # may the user change source now?
    switch_requested = Signal(str, str)   # source id, link
    tip_requested = Signal(str)           # source id
    download_requested = Signal(object)   # a StartRequest
    playlist_requested = Signal(object)   # a list of PlaylistItem

    link_placeholder = "Paste a video link"

    def __init__(
        self,
        source: Source,
        new_session: Callable[[], DownloadSession],
        settings: Settings,
    ) -> None:
        super().__init__()
        self.source = source
        self._new_session = new_session
        self._session = new_session()
        self._settings = settings
        self._declined_link: str | None = None
        # Set by the window: does a download in the list already use this name?
        self.name_in_list: Callable[[Path, str], bool] = lambda folder, name: False
        self._choice: tuple | None = None  # folder, name, type, quality
        # Set by the window: what the Downloads list knows about a video link
        # in a folder ("list", "done" or None), and about a playlist.
        self.video_status: Callable[[str, Path, str | None], str | None] = (
            lambda url, folder, output=None: None)
        self.playlist_seen: Callable[[PlaylistInfo], set[str] | None] = lambda info: None
        self._playlist: PlaylistInfo | None = None

        self._runner = JobRunner(self)
        self._runner.finished.connect(self._on_finished)

        self._create_widgets()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        self.build_layout(layout)
        self._connect_widgets()
        self._update_view()

    # ----- widgets -----

    def _create_widgets(self) -> None:
        self.link_bar = LinkBar(self.tr(self.link_placeholder))
        self.advanced = AdvancedSettings()
        self.notice = plain_label("warning")
        self.notice.setVisible(False)

        self.video_info = QWidget()
        info_layout = QVBoxLayout(self.video_info)
        info_layout.setContentsMargins(0, 0, 0, 0)
        self.video_title = plain_label("videoTitle")
        self.video_details = plain_label("muted")
        info_layout.addWidget(self.video_title)
        info_layout.addWidget(self.video_details)

        self.format_options = FormatOptions()

        self.destination = DestinationForm()
        self._folder_key: tuple | None = None
        self._use_start_folder()

        self.download_button = QPushButton(self.tr("Download"))
        self.download_button.setObjectName("primary")
        self.action_row = QWidget()
        actions = QHBoxLayout(self.action_row)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addWidget(self.download_button)
        actions.addStretch(1)

        self.playlist_panel = PlaylistPanel(self._settings)
        self.playlist_panel.setVisible(False)
        self.details_reader = DetailsReader(
            lambda url, connection: self._session.read_other(url, connection),
            lambda: self._settings.details_wait)
        self.playlist_panel.attach_reader(self.details_reader)
        self.playlist_panel.add_requested.connect(self.playlist_requested.emit)

        self.progress = ProgressPanel()
        self.status = plain_label()
        # A short error; the rest is behind "See more".
        self.error = ShortWarning("", "")
        self.error.setVisible(False)

    def build_layout(self, layout: QVBoxLayout) -> None:
        raise NotImplementedError("Each source page arranges its own widgets")

    def _connect_widgets(self) -> None:
        self.link_bar.link.textChanged.connect(self._on_link_changed)
        self.link_bar.link.returnPressed.connect(self._start_fetch)
        self.link_bar.fetch.clicked.connect(self._start_fetch)
        self.link_bar.cancel_fetch.clicked.connect(self._cancel_work)
        self.advanced.connection_changed.connect(self._on_connection_changed)
        self.destination.browse.clicked.connect(self._choose_folder)
        self.download_button.clicked.connect(lambda: self._start_download())

    # ----- stages -----

    @property
    def stage(self) -> Stage:
        if self._playlist is not None:
            return Stage.PLAYLIST
        if self._session.state in (State.READY, State.CHECKING):
            return Stage.OPTIONS
        return Stage.LINK

    @property
    def locked(self) -> bool:
        """True while work is running: the source can't be changed."""
        return self._session.state in (State.FETCHING, State.CHECKING)

    def _update_view(self) -> None:
        stage = self.stage
        working = self.locked

        self.link_bar.link.setEnabled(not working)
        self.advanced.connection.setEnabled(not working)
        self.link_bar.fetch.setEnabled(
            not working and bool(self.link_bar.link.text().strip()))
        self.link_bar.cancel_fetch.setVisible(working)

        self.playlist_panel.setVisible(stage is Stage.PLAYLIST)
        self.video_info.setVisible(stage is Stage.OPTIONS)
        self.format_options.setVisible(stage is Stage.OPTIONS)
        self.format_options.set_choosable(not working)
        self.destination.setVisible(stage is Stage.OPTIONS)
        for widget in (self.destination.name, self.destination.folder,
                       self.destination.browse):
            widget.setEnabled(not working)

        self.action_row.setVisible(stage is Stage.OPTIONS)
        self.download_button.setEnabled(not working)
        self.progress.setVisible(working)
        self.lock_changed.emit()

    def _show_status(self, text: str) -> None:
        self.error.setVisible(False)
        self.status.setText(text)

    def _back_to_link_stage(self) -> None:
        self._playlist = None
        self.playlist_panel.reset()
        self._session.invalidate()
        self.video_title.setText("")
        self.video_details.setText("")
        self.destination.name.clear()
        self.progress.reset()
        self._use_start_folder(force=True)      # each new video starts afresh

    # ----- hooks for pages -----

    def activated(self) -> None:
        """Called when this page is about to be shown."""
        if not self.locked:
            self._use_start_folder()

    def _use_start_folder(self, force: bool = False) -> None:
        """The folder starts as the source's default (or last used) one. It is
        set again only when that changed (in Settings, or by a download), so a
        folder picked for the video being prepared is not taken away."""
        key = self._settings.folder_key(self.source.id)
        self.destination.folder.set_recent(self._settings.existing_recent_folders())
        if force or key != self._folder_key:
            self._folder_key = key
            self.destination.folder.setText(
                str(self._settings.folder_for(self.source.id)))

    def set_link(self, link: str) -> None:
        self.link_bar.link.setText(link)

    def _set_notice(self, text: str) -> None:
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    # ----- stage 1: link -----

    def _on_link_changed(self) -> None:
        self._declined_link = None
        if self._session.state is State.READY or self._playlist is not None:
            self._back_to_link_stage()
        self._show_status("")
        self._update_view()

    def _on_connection_changed(self) -> None:
        self._set_notice("")
        if self._session.state is State.READY or self._playlist is not None:
            # Media addresses can depend on the connection used to read them.
            self._back_to_link_stage()
            self._show_status(
                self.tr("Connection changed. Click Get details again."))
        self._update_view()

    def _start_fetch(self) -> None:
        link = self.link_bar.link.text().strip()
        if self._session.state not in (State.IDLE, State.READY) or not link:
            return
        if self._redirect_wrong_source(link):
            return
        playlist = self._ask_about_playlist(link)
        if playlist is None:
            return
        self._back_to_link_stage()
        job = self._session.begin_fetch(link, self.advanced.mode(), playlist)
        self._show_status(self.tr("Getting details..."))
        self.progress.set_busy()
        self._update_view()
        self._runner.start(job)

    def _ask_about_playlist(self, link: str) -> bool | None:
        """For a YouTube link that also names a playlist: True to read the
        playlist, False for the video only, None if nothing should be requested.
        Decided from the address alone."""
        if self.source.id != "youtube":
            return False
        kind, list_id = link_kind(link)
        reason = unsupported_list(list_id)
        if kind is LinkKind.LIST and reason:
            self._show_status(reason)
            return None
        if kind is LinkKind.BOTH and reason:
            self._set_notice(self.tr(
                "The link also names a list that can't be used; only the video "
                "is read."))
            return False
        if kind is LinkKind.BOTH:
            return self._ask_video_or_playlist()
        return False

    def _redirect_wrong_source(self, link: str) -> bool:
        """True if the link belongs to another source. Nothing is requested."""
        target = source_for(link)
        if target is None or target.id == self.source.id:
            return False  # an invalid address gets the normal error
        if self._declined_link == link:
            self.tip_requested.emit(target.id)
        elif self._ask_switch(target):
            self.switch_requested.emit(target.id, link)
        else:
            self._declined_link = link
            self._show_status(
                self.tr("This link needs the {} source.").format(target.name))
        return True

    def _cancel_work(self) -> None:
        if self.locked:
            self._session.cancel()
            self.link_bar.cancel_fetch.setEnabled(False)
            self._show_status(self.tr("Cancelling..."))

    # ----- stage 2: options -----

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Choose a download folder"),
            self.destination.folder.text())
        if chosen:
            folder = Path(chosen)
            self._settings.add_recent_folder(folder)
            self.destination.folder.set_recent(self._settings.existing_recent_folders())
            self.destination.folder.setText(str(folder))

    def _start_download(self) -> None:
        """Check for an existing file first; nothing is downloaded yet."""
        if self._session.state is not State.READY:
            return
        typed = self.destination.name.text().strip()
        if typed and not sanitize_filename(typed):
            self._show_status(self.tr("That file name can't be used."))
            return
        self._choice = (Path(self.destination.folder.text()), typed or None,
                        self.format_options.mode(),
                        self.format_options.max_quality())
        if self.format_options.mode() is DownloadMode.AUDIO_ONLY:
            self._session.output_audio = self.format_options.output()
        else:
            self._session.output_video = self.format_options.output()
        job = self._session.begin_check(*self._choice)
        self._show_status(self.tr("Checking the file name..."))
        self.progress.set_busy()
        self._update_view()
        self._runner.start(job)

    def _hand_over(self, overwrite: bool) -> None:
        """Give the session to the Downloads list and start afresh."""
        folder, name, mode, max_quality = self._choice
        self._settings.remember_folder(self.source.id, folder)
        request = StartRequest(self._session, folder, name, mode, max_quality,
                               overwrite)
        self.download_requested.emit(request)

    def accepted(self) -> None:
        """The Downloads list took the download (or the playlist's videos)."""
        self._session = self._new_session()
        self._back_to_link_stage()
        self.link_bar.link.clear()
        self._set_notice("")
        self._show_status("")
        self._update_view()

    def name_taken(self, free_name: str) -> None:
        """Another download in the list will use this file name. Nothing was
        added; a free name is suggested."""
        self.destination.name.setText(free_name)
        self.destination.name.setFocus()
        self.destination.name.selectAll()
        self._show_status(self.tr(
            "Another download in the list will use that file name. A free name "
            "was filled in; change it if you like, then click Download."))

    @property
    def session(self) -> DownloadSession:
        return self._session

    # ----- results from the background thread -----

    @Slot(object)
    def _on_finished(self, outcome) -> None:
        was_checking = self._session.state is State.CHECKING
        report = self._session.finish(outcome)
        self.link_bar.cancel_fetch.setEnabled(True)
        self.progress.reset()
        if was_checking:
            self._update_view()
            self._after_check(report)
        else:
            self._show_fetch_report(report)
            self._update_view()

    def _after_check(self, report) -> None:
        if report.cancelled or report.outcome.kind is OutcomeKind.STOPPED:
            self._show_status(self.tr("Cancelled."))
            return
        if report.outcome.kind is OutcomeKind.FAILED:
            self._show_error(report.outcome.error)
            return
        self._show_status("")
        existing = report.outcome.existing
        if existing is None:
            self._hand_over(False)
        elif self._ask_overwrite(existing):
            self._hand_over(True)
        else:
            folder, name = self._choice[0], self._choice[1]
            base = name or (existing.stem if existing else "")
            if base:  # offer the first free "name (1)"
                self.destination.name.setText(numbered_name(
                    base, lambda n: name_in_use(folder, n)
                    or self.name_in_list(folder, n)))
            self.destination.name.setFocus()
            self.destination.name.selectAll()
            self._show_status(
                self.tr("Change the file name, then click Download."))

    def _show_fetch_report(self, report) -> None:
        error = report.outcome.error
        if (not report.cancelled and error is not None
                and error.kind is ErrorKind.PLAYLIST and error.playlist is not None):
            self._show_playlist(error.playlist)
        elif self._session.state is State.READY:
            info = self._session.info
            self.video_title.setText(info.title)
            self.video_details.setText(describe_video(info))
            self.format_options.set_defaults(self._settings.audio_format,
                                             self._settings.video_format)
            self.format_options.load(info)
            self.destination.name.setText(sanitize_filename(info.title))
            self._show_status("")
        elif report.cancelled:
            self._show_status(self.tr("Cancelled."))
        elif report.outcome.error is not None:
            self._show_error(report.outcome.error)

    def _show_playlist(self, info: PlaylistInfo) -> None:
        if not info.entries:
            self._show_status(self.tr("This playlist has no videos."))
            return
        self._playlist = info
        self.playlist_panel.show_playlist(
            info, self.source.id, self.advanced.mode(),
            self.video_status, self.playlist_seen)
        self._show_status("")

    def _show_error(self, error) -> None:
        # The connection box is locked while work runs, so this is the one used.
        short, details = error_text(error.kind, error.detail, self.advanced.mode())
        self.status.setText("")
        self.error.set_text(short, details)
        self.error.setVisible(True)

    # ----- questions -----

    def _ask_yes_no(self, title: str, text: str, default_yes: bool) -> bool:
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        return QMessageBox.question(
            self, title, text, yes | no, yes if default_yes else no) == yes

    def _ask_video_or_playlist(self) -> bool | None:
        """True: read the playlist. False: the video only. None: closed."""
        box = QMessageBox(self)
        box.setWindowTitle(self.tr("Video or playlist"))
        box.setText(self.tr(
            "This link is a video that is part of a playlist. What do you want?"))
        video = box.addButton(self.tr("This video only"),
                              QMessageBox.ButtonRole.AcceptRole)
        playlist = box.addButton(self.tr("Show the playlist"),
                                 QMessageBox.ButtonRole.ActionRole)
        box.addButton(self.tr("Close"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(video)
        box.exec()
        clicked = box.clickedButton()
        if clicked == video:
            return False
        return True if clicked == playlist else None

    def _ask_switch(self, target: Source) -> bool:
        return self._ask_yes_no(
            self.tr("Different source"),
            self.tr("This link belongs to the {} source. Switch to it?")
            .format(get_source(target.id).name), True)

    def _ask_overwrite(self, path: Path | None) -> bool:
        """True to overwrite; False to rename. Closing the box means rename."""
        box = QMessageBox(self)
        box.setWindowTitle(self.tr("File already exists"))
        file = path.name if path else self.destination.name.text()
        box.setText(self.tr(
            "“{}” already exists.\nIf you overwrite it, the old file is replaced "
            "only after the new download succeeds.").format(file))
        rename = box.addButton(self.tr("Rename"), QMessageBox.ButtonRole.AcceptRole)
        overwrite = box.addButton(
            self.tr("Overwrite"), QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(rename)
        box.setEscapeButton(rename)
        box.exec()
        return box.clickedButton() == overwrite

    # ----- closing -----

    def shutdown(self) -> None:
        """Stop background work before the app closes."""
        if self.locked:
            self._session.cancel()
        self._runner.wait(15)
