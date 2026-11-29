"""Behavior shared by every download page.

A page subclasses DownloadFlowPage and arranges the widgets in build_layout(), so
its layout and options can change without touching other pages. This file holds
the stages (link -> details -> downloading -> done) and the download controls.
It talks to the DownloadSession, never to yt-dlp directly.
"""

from enum import Enum
from pathlib import Path

from PySide6.QtCore import QTimer, Signal, Slot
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
from app.core.models import ConnectionMode, PendingDownload, Progress
from app.core.retry import AutoRetry
from app.core.session import DownloadSession, OutcomeKind, Report, State
from app.engine.errors import ErrorKind
from app.engine.ytdlp import RETRYABLE
from app.infra.settings import Settings
from app.sites.base import Source
from app.sites.registry import get_source, source_for
from app.ui.job_runner import JobRunner
from app.ui.widgets.advanced_settings import AdvancedSettings
from app.ui.widgets.common import plain_label
from app.ui.widgets.destination import DestinationForm
from app.ui.widgets.format_options import FormatOptions
from app.ui.widgets.link_bar import LinkBar
from app.ui.widgets.progress_panel import ProgressPanel
from app.ui.widgets.short_warning import ShortWarning


class Stage(Enum):
    LINK = 1          # link and Get details only
    OPTIONS = 2       # details shown; choose where and how to save
    DOWNLOADING = 3   # downloading or paused
    DONE = 4          # finished; offer a new download


class DownloadFlowPage(QWidget):
    lock_changed = Signal()               # may the user change source now?
    switch_requested = Signal(str, str)   # source id, link
    tip_requested = Signal(str)           # source id

    link_placeholder = "Paste a video link"

    def __init__(
        self, source: Source, session: DownloadSession, settings: Settings
    ) -> None:
        super().__init__()
        self.source = source
        self._session = session
        self._settings = settings
        self._done = False
        self._pausing = False
        self._declined_link: str | None = None
        self._cant_resume = False
        self._asking = False  # a question is open: don't retry behind it

        self._retry = AutoRetry()
        self._retry_message = ""  # the error that led to the countdown
        self._retry_timer = QTimer(self)
        self._retry_timer.setInterval(1000)
        self._retry_timer.timeout.connect(self._on_retry_tick)

        self._runner = JobRunner(self)
        self._runner.progress.connect(self._on_progress)
        self._runner.status.connect(self._on_status)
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
        self.destination.folder.setText(str(self._settings.download_folder))

        self.download_button = QPushButton(self.tr("Download"))
        self.download_button.setObjectName("primary")
        self.pause_button = QPushButton(self.tr("Pause"))
        self.cancel_button = QPushButton(self.tr("Cancel"))
        self.new_button = QPushButton(self.tr("New download"))
        self.new_button.setObjectName("primary")
        self.retry_button = QPushButton(self.tr("Retry now"))
        self.start_again_button = QPushButton(self.tr("Start again"))
        self.action_row = QWidget()
        actions = QHBoxLayout(self.action_row)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(10)
        for button in (self.download_button, self.retry_button,
                       self.pause_button, self.start_again_button,
                       self.cancel_button, self.new_button):
            actions.addWidget(button)
        actions.addStretch(1)

        self.cant_resume = ShortWarning(
            self.tr(ErrorKind.CANT_RESUME.value),
            self.tr(
                "The site no longer offers the same video or audio data that this "
                "download started with, or the app has no record of it. Adding to "
                "the saved part could damage the file.\n\n"
                "You can try another connection in Advanced settings and click "
                "Resume. The saved part is kept until you click Start again or "
                "Cancel; both delete it."))

        self.progress = ProgressPanel()
        self.status = plain_label()

    def build_layout(self, layout: QVBoxLayout) -> None:
        raise NotImplementedError("Each source page arranges its own widgets")

    def _connect_widgets(self) -> None:
        self.link_bar.link.textChanged.connect(self._on_link_changed)
        self.link_bar.link.returnPressed.connect(self._start_fetch)
        self.link_bar.fetch.clicked.connect(self._start_fetch)
        self.link_bar.cancel_fetch.clicked.connect(self._cancel_fetch)
        self.advanced.connection_changed.connect(self._on_connection_changed)
        self.destination.browse.clicked.connect(self._choose_folder)
        self.download_button.clicked.connect(lambda: self._start_download())
        self.pause_button.clicked.connect(self._pause_or_resume)
        self.cancel_button.clicked.connect(self._cancel_download)
        self.new_button.clicked.connect(self._new_download)
        self.retry_button.clicked.connect(self._retry_now)
        self.start_again_button.clicked.connect(lambda: self._start_again())

    # ----- stages -----

    @property
    def stage(self) -> Stage:
        state = self._session.state
        if state in (State.DOWNLOADING, State.PAUSED):
            return Stage.DOWNLOADING
        if self._done and state in (State.IDLE, State.READY):
            return Stage.DONE  # a restored download has no details to go back to
        if state is State.READY:
            return Stage.OPTIONS
        return Stage.LINK

    @property
    def locked(self) -> bool:
        """True while work is running or paused: the source can't be changed."""
        return self._session.state in (
            State.FETCHING, State.DOWNLOADING, State.PAUSED)

    def _update_view(self) -> None:
        stage = self.stage
        state = self._session.state
        fetching = state is State.FETCHING
        idle = state in (State.IDLE, State.READY)

        self.link_bar.link.setEnabled(idle)
        # While paused, the user (and only the user) may change the connection.
        self.advanced.connection.setEnabled(idle or state is State.PAUSED)
        self.link_bar.fetch.setEnabled(
            idle and bool(self.link_bar.link.text().strip()))
        self.link_bar.cancel_fetch.setVisible(fetching)

        self.video_info.setVisible(stage is not Stage.LINK)
        # A restored download has no details, so there is nothing to choose.
        self.format_options.setVisible(
            stage is not Stage.LINK and self._session.info is not None)
        self.format_options.set_choosable(stage is Stage.OPTIONS)
        self.destination.setVisible(stage is not Stage.LINK)
        for widget in (self.destination.name, self.destination.browse):
            widget.setEnabled(stage is Stage.OPTIONS)

        self.action_row.setVisible(stage is not Stage.LINK)
        self.download_button.setVisible(stage is Stage.OPTIONS)
        self.pause_button.setVisible(stage is Stage.DOWNLOADING)
        self.cancel_button.setVisible(stage is Stage.DOWNLOADING)
        self.new_button.setVisible(stage is Stage.DONE)
        paused = state is State.PAUSED
        waiting = self._retry.waiting
        self.pause_button.setText(
            self.tr("Resume") if paused and not waiting else self.tr("Pause"))
        self.retry_button.setVisible(paused and waiting)
        stuck = paused and self._cant_resume
        self.cant_resume.setVisible(stuck)
        self.start_again_button.setVisible(stuck)
        self.pause_button.setEnabled(not self._pausing)
        self.cancel_button.setEnabled(not self._pausing)

        self.progress.setVisible(
            fetching or stage in (Stage.DOWNLOADING, Stage.DONE))
        self.lock_changed.emit()

    def _back_to_link_stage(self) -> None:
        self._session.invalidate()
        self._done = False
        self._cant_resume = False
        self._stop_retrying(reset=True)
        self.video_title.setText("")
        self.video_details.setText("")
        self.destination.name.clear()
        self.progress.reset()

    # ----- hooks for pages -----

    def activated(self) -> None:
        """Called when this page's source gets selected."""

    def set_link(self, link: str) -> None:
        self.link_bar.link.setText(link)

    def restore(self, pending: PendingDownload) -> None:
        """Show the download saved by an earlier run, paused. Requests nothing."""
        request = pending.request
        self.set_link(request.url)
        self.advanced.set_mode(request.connection)
        if request.connection is ConnectionMode.DIRECT:
            self.advanced.show_section()  # so the warning is in view
        self._session.restore(pending)
        self.video_title.setText(pending.title)
        kind = request.mode.value.capitalize()
        if request.max_quality is not None and request.mode.name != "AUDIO_ONLY":
            kind += self.tr(", up to {}p").format(request.max_quality)
        self.video_details.setText(kind)
        self.destination.folder.setText(str(request.folder))
        self.destination.name.setText(request.name or "")
        self.status.setText(self.tr(
            "This download wasn't finished. Nothing is requested until you "
            "click Resume."))
        self._update_view()

    def _set_notice(self, text: str) -> None:
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    # ----- stage 1: link -----

    def _on_link_changed(self) -> None:
        self._declined_link = None
        if self._session.state is State.READY or self._done:
            self._back_to_link_stage()
        self.status.setText("")
        self._update_view()

    def _on_connection_changed(self) -> None:
        self._set_notice("")
        if self._session.state is State.PAUSED:
            # A countdown must not continue over a connection just changed.
            self._stop_retrying(reset=True)
            self._session.set_connection(self.advanced.mode())
            self.status.setText(
                self.tr("Connection changed. Click Resume to continue."))
        elif self._session.state is State.READY:
            # Media addresses can depend on the connection used to read them.
            self._back_to_link_stage()
            self.status.setText(
                self.tr("Connection changed. Click Get details again."))
        self._update_view()

    def _start_fetch(self) -> None:
        link = self.link_bar.link.text().strip()
        if self._session.state not in (State.IDLE, State.READY) or not link:
            return
        if self._redirect_wrong_source(link):
            return
        self._back_to_link_stage()
        job = self._session.begin_fetch(link, self.advanced.mode())
        self.status.setText(self.tr("Getting details..."))
        self.progress.set_busy()
        self._update_view()
        self._runner.start(job)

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
            self.status.setText(
                self.tr("This link needs the {} source.").format(target.name))
        return True

    def _cancel_fetch(self) -> None:
        if self._session.state is State.FETCHING:
            self._session.cancel()
            self.link_bar.cancel_fetch.setEnabled(False)
            self.status.setText(self.tr("Cancelling..."))

    # ----- stage 2: options -----

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Choose a download folder"),
            self.destination.folder.text())
        if chosen:
            folder = Path(chosen)
            self.destination.folder.setText(str(folder))
            self._settings.download_folder = folder

    def _start_download(self, overwrite: bool = False) -> None:
        if self.stage is not Stage.OPTIONS:
            return
        typed = self.destination.name.text().strip()
        if typed and not sanitize_filename(typed):
            self.status.setText(self.tr("That file name can't be used."))
            return
        self._stop_retrying(reset=True)
        job = self._session.begin_download(
            Path(self.destination.folder.text()), typed or None,
            self._runner.progress.emit, self._runner.status.emit,
            overwrite=overwrite, mode=self.format_options.mode(),
            max_quality=self.format_options.max_quality())
        self.progress.reset()
        self._run_download(job, self.tr("Starting download..."))

    def _run_download(self, job, message: str) -> None:
        self._pausing = False
        self._cant_resume = False
        self.status.setText(message)
        self.progress.set_busy()
        self._update_view()
        self._runner.start(job)

    # ----- stage 3: downloading -----

    def _pause_or_resume(self) -> None:
        if self._session.state is State.DOWNLOADING:
            self._pausing = True
            self._session.request_stop()
            self.status.setText(self.tr("Pausing..."))
            self._update_view()
        elif self._session.state is State.PAUSED:
            if self._retry.waiting:  # the button reads "Pause": stop counting
                self._stop_retrying(reset=True)
                self.status.setText(self.tr(
                    "Paused. Automatic retry stopped. Click Resume to continue."))
                self._update_view()
            else:
                self._retry.reset()
                self._resume()

    def _resume(self) -> None:
        job = self._session.begin_resume(
            self._runner.progress.emit, self._runner.status.emit)
        self._run_download(job, self.tr("Resuming..."))

    def _start_again(self, overwrite: bool = False) -> None:
        if self._session.request is None:
            return
        self._stop_retrying(reset=True)
        job = self._session.begin_again(
            self._runner.progress.emit, self._runner.status.emit,
            overwrite=overwrite)
        if job is None:
            self.status.setText(self.tr(
                "The old partial files couldn't be deleted. Close any program "
                "using them, then try again."))
            return
        self._done = False
        self.progress.reset()
        self._run_download(job, self.tr("Starting again..."))

    def _cancel_download(self) -> None:
        if self._retry.waiting:
            # No retry may start while the question is open.
            self._stop_retrying()
            self.status.setText(self.tr("Paused. Automatic retry stopped."))
            self._update_view()
        self._asking = True
        try:
            confirmed = self._ask_cancel()
        finally:
            self._asking = False
        if not confirmed:
            return
        # The download may have finished or paused while the question was open.
        if self._session.state is State.DOWNLOADING:
            self._pausing = True
            self._session.cancel()
            self.status.setText(self.tr("Cancelling..."))
        elif self._session.state is State.PAUSED:
            self._stop_retrying(reset=True)
            cleaned = self._session.cancel()
            self._cant_resume = False
            self.progress.reset()
            self._show_cancelled(cleaned)
        self._update_view()

    # ----- automatic retry -----

    def _maybe_schedule_retry(self, error) -> None:
        """After a failed download, start the countdown if the user asked for it."""
        if (not self._settings.auto_retry
                or self._session.state is not State.PAUSED
                or error is None
                or error.kind not in RETRYABLE):
            return
        limited = (self.source.server_retry_delays
                   if error.kind is ErrorKind.SERVER_UNAVAILABLE else None)
        self._retry_message = self.status.text()
        if self._retry.schedule(limited):
            self._show_countdown()
            self._retry_timer.start()
        else:
            self.status.setText(self._retry_message + "\n" + self.tr(
                "All automatic retries were used. The download stays paused."))

    def _show_countdown(self) -> None:
        self.status.setText(self._retry_message + "\n" + self.tr(
            "Automatic retry {} of {} in {} s.").format(
                self._retry.number, self._retry.limit, self._retry.remaining))

    def _on_retry_tick(self) -> None:
        if self._asking:
            return
        if not self._retry.waiting or self._session.state is not State.PAUSED:
            self._stop_retrying()
        elif not self._settings.auto_retry:  # turned off during the countdown
            self._stop_retrying(reset=True)
            self.status.setText(self._retry_message)
            self._update_view()
        elif self._retry.tick():
            self._retry_timer.stop()
            self._resume()
        else:
            self._show_countdown()

    def _retry_now(self) -> None:
        if self._retry.waiting and self._session.state is State.PAUSED:
            self._stop_retrying()  # this retry still counts
            self._resume()

    def _stop_retrying(self, reset: bool = False) -> None:
        self._retry_timer.stop()
        if reset:
            self._retry.reset()
        else:
            self._retry.stop()

    def _show_cancelled(self, cleaned: bool) -> None:
        self.status.setText(
            self.tr("Download cancelled.") if cleaned else self.tr(
                "Cancelled, but some partial files couldn't be deleted. "
                "See the .incomplete folder in your download folder."))

    # ----- done -----

    def _new_download(self) -> None:
        self._back_to_link_stage()
        self.link_bar.link.clear()
        self.status.setText("")
        self.activated()
        self._update_view()

    # ----- results from the background thread -----

    @Slot(object)
    def _on_progress(self, progress: Progress) -> None:
        if self._session.state is State.DOWNLOADING:
            self.progress.show_progress(progress)

    @Slot(str)
    def _on_status(self, message: str) -> None:
        if self._session.state is State.DOWNLOADING and not self._pausing:
            self.status.setText(message)
            if message.startswith(("Combining", "Saving")):
                self.progress.set_busy()

    @Slot(object)
    def _on_finished(self, outcome) -> None:
        was_fetching = self._session.state is State.FETCHING
        report = self._session.finish(outcome)
        self._pausing = False
        self.link_bar.cancel_fetch.setEnabled(True)
        if was_fetching:
            self._show_fetch_report(report)
            self._update_view()
            return
        existing = self._show_download_report(report)
        if outcome.kind is OutcomeKind.FAILED and not report.cancelled:
            self._maybe_schedule_retry(outcome.error)
        if self._session.state is not State.PAUSED:
            self._retry.reset()
        self._update_view()
        if existing is not None:
            self._resolve_existing_file(existing)

    def _show_fetch_report(self, report: Report) -> None:
        self.progress.reset()
        if self._session.state is State.READY:
            info = self._session.info
            self.video_title.setText(info.title)
            self.video_details.setText(describe_video(info))
            self.format_options.load(info)
            self.destination.name.setText(sanitize_filename(info.title))
            self.status.setText("")
        elif report.cancelled:
            self.status.setText(self.tr("Cancelled."))
        elif report.outcome.error is not None:
            self._show_error(report.outcome.error)

    def _show_download_report(self, report: Report):
        """Update the page. Returns the result if the file already existed."""
        outcome = report.outcome
        if outcome.kind is OutcomeKind.COMPLETED:
            result = outcome.result
            if result.already_existed:
                self.progress.reset()
                self.status.setText(self.tr(
                    "A file with this name already exists. Nothing was changed."))
                return result
            self._done = True
            self.progress.complete()
            message = self.tr("Done.")
            if result.path:
                message += "\n" + str(result.path)
            self.status.setText(message)
        elif report.cancelled:
            self.progress.reset()
            self._show_cancelled(not report.cleanup_failed)
        elif outcome.kind is OutcomeKind.STOPPED:
            self.progress.freeze()
            self.status.setText(
                self.tr("Paused. Click Resume to continue, or Cancel."))
        elif outcome.error.kind is ErrorKind.CANT_RESUME:
            self.progress.freeze()
            self._cant_resume = True  # explained by the cant_resume box
            self.status.setText("")
        else:
            self.progress.freeze()
            self._show_error(outcome.error)
        return None

    def _resolve_existing_file(self, result) -> None:
        overwrite = self._ask_overwrite(result.path)
        if self._session.info is None:  # a restored download: no options shown
            if overwrite:
                self._start_again(overwrite=True)
            else:
                self.status.setText(self.tr(
                    "Click Get details, then change the file name."))
        elif overwrite:
            self._start_download(overwrite=True)
        else:
            self.destination.name.setFocus()
            self.destination.name.selectAll()
            self.status.setText(
                self.tr("Change the file name, then click Download."))

    def _show_error(self, error) -> None:
        message = f"{error.user_message}  [{error.kind.name}]"
        # The connection box is locked while work runs, so this is the one used.
        if (error.kind in (ErrorKind.SIGN_IN_REQUIRED, ErrorKind.NETWORK)
                and self.advanced.mode() is ConnectionMode.SYSTEM_PROXY):
            message += "\n" + self.tr(
                "If a VPN is on, turning it off may help. Without it, System proxy "
                "may show your own IP address, so turn it off only if that is "
                "safe for you.")
        if error.kind.name == "FILE_PROBLEM" and error.detail:
            message += "\n" + error.detail
        if self._session.state is State.PAUSED:
            message += "\n" + self.tr("Click Resume to try again, or Cancel.")
        self.status.setText(message + "\n" + self.tr("Details are in the log file."))

    # ----- questions -----

    def _ask_yes_no(self, title: str, text: str, default_yes: bool) -> bool:
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        return QMessageBox.question(
            self, title, text, yes | no, yes if default_yes else no) == yes

    def _ask_switch(self, target: Source) -> bool:
        return self._ask_yes_no(
            self.tr("Different source"),
            self.tr("This link belongs to the {} source. Switch to it?")
            .format(get_source(target.id).name), True)

    def _ask_cancel(self) -> bool:
        return self._ask_yes_no(
            self.tr("Cancel download"),
            self.tr("Cancel this download and delete its partial files?"), False)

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

    def is_downloading(self) -> bool:
        return self._session.state is State.DOWNLOADING

    def shutdown(self) -> None:
        """Stop background work before the app closes. Partial files are kept."""
        self._stop_retrying()
        if self._session.state is State.FETCHING:
            self._session.cancel()
        elif self._session.state is State.DOWNLOADING:
            self._session.request_stop()
        self._runner.wait(15)
