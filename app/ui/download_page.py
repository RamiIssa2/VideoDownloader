"""The Download page. It talks to the DownloadSession, never to yt-dlp directly."""

from pathlib import Path

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app.core.filenames import sanitize_filename
from app.core.formatting import describe_video, format_progress
from app.core.models import ConnectionMode, Progress
from app.core.session import DownloadSession, OutcomeKind, Report, State
from app.infra.settings import Settings
from app.ui.job_runner import JobRunner

_PROGRESS_STEPS = 1000


class DownloadPage(QWidget):
    def __init__(self, session: DownloadSession, settings: Settings) -> None:
        super().__init__()
        self._session = session
        self._settings = settings
        self._stopping = False

        self._runner = JobRunner(self)
        self._runner.progress.connect(self._on_progress)
        self._runner.status.connect(self._on_status)
        self._runner.finished.connect(self._on_finished)

        self._build_widgets()
        self._connect_widgets()
        self._update_controls()

    # ----- layout -----

    def _build_widgets(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(12)

        heading = QLabel(self.tr("Download"))
        heading.setObjectName("pageTitle")
        layout.addWidget(heading)

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(14)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self._link = QLineEdit()
        self._link.setPlaceholderText(self.tr("Paste a video link"))
        self._fetch = QPushButton(self.tr("Get details"))
        link_row = QHBoxLayout()
        link_row.setSpacing(10)
        link_row.addWidget(self._link, 1)
        link_row.addWidget(self._fetch)
        form.addRow(self.tr("Link"), link_row)

        self._video_title = self._plain_label("videoTitle")
        self._video_details = self._plain_label("muted")
        details = QVBoxLayout()
        details.addWidget(self._video_title)
        details.addWidget(self._video_details)
        form.addRow("", details)

        self._folder = QLineEdit(str(self._settings.download_folder))
        self._folder.setReadOnly(True)
        self._browse = QPushButton(self.tr("Browse"))
        folder_row = QHBoxLayout()
        folder_row.setSpacing(10)
        folder_row.addWidget(self._folder, 1)
        folder_row.addWidget(self._browse)
        form.addRow(self.tr("Save to"), folder_row)

        self._name = QLineEdit()
        self._name.setPlaceholderText(self.tr("Filled in after Get details"))
        form.addRow(self.tr("File name"), self._name)
        layout.addLayout(form)

        self._advanced_toggle = QToolButton()
        self._advanced_toggle.setCheckable(True)
        self._advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self._advanced_toggle.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        layout.addWidget(self._advanced_toggle)

        self._advanced = QWidget()
        advanced = QFormLayout(self._advanced)
        advanced.setContentsMargins(18, 0, 0, 0)
        self._connection = QComboBox()
        self._connection.addItem(
            self.tr("System proxy"), ConnectionMode.SYSTEM_PROXY.value)
        self._connection.addItem(self.tr("Direct"), ConnectionMode.DIRECT.value)
        advanced.addRow(self.tr("Connection"), self._connection)
        self._warning = self._plain_label("warning")
        self._warning.setText(self.tr(
            "Direct skips the system proxy. Websites and your internet provider "
            "may see your own IP address. Use it only if that is safe for you."))
        advanced.addRow(self._warning)
        self._advanced.setVisible(False)
        self._warning.setVisible(False)
        layout.addWidget(self._advanced)
        self._update_advanced_title()

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self._download = QPushButton(self.tr("Download"))
        self._download.setObjectName("primary")
        self._stop_resume = QPushButton(self.tr("Stop"))
        self._cancel = QPushButton(self.tr("Cancel"))
        for button in (self._download, self._stop_resume, self._cancel):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self._bar = QProgressBar()
        self._bar.setTextVisible(False)
        self._reset_bar()
        layout.addWidget(self._bar)
        self._progress_text = self._plain_label("muted")
        layout.addWidget(self._progress_text)
        self._status = self._plain_label("")
        layout.addWidget(self._status)
        layout.addStretch(1)

    def _plain_label(self, object_name: str) -> QLabel:
        label = QLabel()
        label.setObjectName(object_name)
        # Titles come from websites: never interpret them as rich text.
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        return label

    def _connect_widgets(self) -> None:
        self._link.textChanged.connect(self._on_link_changed)
        self._link.returnPressed.connect(self._start_fetch)
        self._fetch.clicked.connect(self._start_fetch)
        self._browse.clicked.connect(self._choose_folder)
        self._advanced_toggle.toggled.connect(self._toggle_advanced)
        self._connection.currentIndexChanged.connect(self._on_connection_changed)
        self._download.clicked.connect(self._start_download)
        self._stop_resume.clicked.connect(self._stop_or_resume)
        self._cancel.clicked.connect(self._cancel_clicked)

    # ----- state -----

    def _connection_mode(self) -> ConnectionMode:
        return ConnectionMode(self._connection.currentData())

    def _update_controls(self) -> None:
        state = self._session.state
        editable = state in (State.IDLE, State.READY)
        for widget in (self._link, self._browse, self._connection):
            widget.setEnabled(editable)
        self._fetch.setEnabled(editable and bool(self._link.text().strip()))
        self._name.setEnabled(state is State.READY)
        self._download.setEnabled(state is State.READY)
        paused = state is State.PAUSED
        self._stop_resume.setText(self.tr("Resume") if paused else self.tr("Stop"))
        self._stop_resume.setEnabled(
            paused or (state is State.DOWNLOADING and not self._stopping))
        self._cancel.setEnabled(
            state in (State.FETCHING, State.DOWNLOADING, State.PAUSED))

    def _reset_bar(self) -> None:
        self._bar.setRange(0, _PROGRESS_STEPS)
        self._bar.setValue(0)

    def _set_busy_bar(self) -> None:
        self._bar.setRange(0, 0)  # animated "working" bar

    def _clear_progress(self) -> None:
        self._reset_bar()
        self._progress_text.setText("")

    def _clear_details(self) -> None:
        self._video_title.setText("")
        self._video_details.setText("")
        self._name.clear()
        self._clear_progress()

    # ----- user actions -----

    def _on_link_changed(self) -> None:
        if self._session.state is State.READY:
            self._session.invalidate()
            self._clear_details()
            self._status.setText("")
        self._update_controls()

    def _on_connection_changed(self) -> None:
        self._warning.setVisible(self._connection_mode() is ConnectionMode.DIRECT)
        self._update_advanced_title()
        if self._session.state is State.READY:
            # Media addresses can depend on the connection used to read them.
            self._session.invalidate()
            self._clear_details()
            self._status.setText(
                self.tr("Connection changed. Click Get details again."))
        self._update_controls()

    def _toggle_advanced(self, expanded: bool) -> None:
        self._advanced.setVisible(expanded)
        self._advanced_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)

    def _update_advanced_title(self) -> None:
        # The current connection stays visible even while the section is closed.
        self._advanced_toggle.setText(self.tr("Advanced settings (connection: {})")
                                      .format(self._connection.currentText()))

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, self.tr("Choose a download folder"), self._folder.text())
        if chosen:
            folder = Path(chosen)
            self._folder.setText(str(folder))
            self._settings.download_folder = folder

    def _start_fetch(self) -> None:
        if (self._session.state not in (State.IDLE, State.READY)
                or not self._link.text().strip()):
            return
        job = self._session.begin_fetch(self._link.text(), self._connection_mode())
        self._clear_details()
        self._status.setText(self.tr("Getting details..."))
        self._set_busy_bar()
        self._update_controls()
        self._runner.start(job)

    def _start_download(self) -> None:
        if self._session.state is not State.READY:
            return
        typed = self._name.text().strip()
        if typed and not sanitize_filename(typed):
            self._status.setText(self.tr("That file name can't be used."))
            return
        job = self._session.begin_download(
            Path(self._folder.text()), typed or None,
            self._runner.progress.emit, self._runner.status.emit)
        self._clear_progress()
        self._run_download(job, self.tr("Starting download..."))

    def _stop_or_resume(self) -> None:
        if self._session.state is State.DOWNLOADING:
            self._stopping = True
            self._session.request_stop()
            self._status.setText(self.tr("Stopping..."))
            self._update_controls()
        elif self._session.state is State.PAUSED:
            job = self._session.begin_resume(
                self._runner.progress.emit, self._runner.status.emit)
            self._run_download(job, self.tr("Resuming..."))

    def _run_download(self, job, message: str) -> None:
        self._stopping = False
        self._status.setText(message)
        self._set_busy_bar()
        self._update_controls()
        self._runner.start(job)

    def _cancel_clicked(self) -> None:
        if self._session.state is State.FETCHING:
            self._session.cancel()
            return
        answer = QMessageBox.question(
            self, self.tr("Cancel download"),
            self.tr("Cancel this download and delete its partial files?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        # The download may have finished or stopped while the question was open.
        if self._session.state is State.DOWNLOADING:
            self._stopping = True
            self._session.cancel()
            self._status.setText(self.tr("Cancelling..."))
        elif self._session.state is State.PAUSED:
            cleaned = self._session.cancel()
            self._clear_progress()
            self._show_cancelled(cleaned)
        self._update_controls()

    def _show_cancelled(self, cleaned: bool) -> None:
        self._status.setText(
            self.tr("Download cancelled.") if cleaned else self.tr(
                "Cancelled, but some partial files couldn't be deleted. "
                "See the .incomplete folder in your download folder."))

    # ----- results from the background thread -----

    @Slot(object)
    def _on_progress(self, progress: Progress) -> None:
        if self._session.state is not State.DOWNLOADING:
            return
        if progress.percent is None:
            self._set_busy_bar()
        else:
            self._bar.setRange(0, _PROGRESS_STEPS)
            self._bar.setValue(int(progress.percent * _PROGRESS_STEPS / 100))
        self._progress_text.setText(format_progress(progress, "  ·  "))

    @Slot(str)
    def _on_status(self, message: str) -> None:
        if self._session.state is State.DOWNLOADING and not self._stopping:
            self._status.setText(message)
            if message.startswith("Combining"):
                self._set_busy_bar()

    @Slot(object)
    def _on_finished(self, outcome) -> None:
        was_fetching = self._session.state is State.FETCHING
        last_value = max(self._bar.value(), 0)
        report = self._session.finish(outcome)
        self._stopping = False
        self._reset_bar()
        if was_fetching:
            self._show_fetch_report(report)
        else:
            self._show_download_report(report, last_value)
        self._update_controls()

    def _show_fetch_report(self, report: Report) -> None:
        outcome = report.outcome
        if self._session.state is State.READY:
            info = self._session.info
            self._video_title.setText(info.title)
            self._video_details.setText(describe_video(info))
            self._name.setText(sanitize_filename(info.title))
            self._status.setText(self.tr("Ready to download."))
        elif report.cancelled:
            self._status.setText(self.tr("Cancelled."))
        elif outcome.error is not None:
            self._show_error(outcome.error)

    def _show_download_report(self, report: Report, last_value: int) -> None:
        outcome = report.outcome
        if outcome.kind is OutcomeKind.COMPLETED:
            result = outcome.result
            if result.already_existed:
                message = self.tr("A file with this name already exists. Nothing "
                                  "was overwritten. Change the name to save a copy.")
                self._progress_text.setText("")
            else:
                self._bar.setValue(_PROGRESS_STEPS)
                message = self.tr("Done.")
            if result.path:
                message += "\n" + str(result.path)
            self._status.setText(message)
        elif report.cancelled:
            self._progress_text.setText("")
            self._show_cancelled(not report.cleanup_failed)
        elif outcome.kind is OutcomeKind.STOPPED:
            self._bar.setValue(last_value)
            self._status.setText(
                self.tr("Stopped. Click Resume to continue, or Cancel."))
        else:
            if self._session.state is State.PAUSED:
                self._bar.setValue(last_value)
            self._show_error(outcome.error)

    def _show_error(self, error) -> None:
        message = f"{error.user_message}  [{error.kind.name}]"
        if self._session.state is State.PAUSED:
            message += "\n" + self.tr("Click Resume to try again, or Cancel.")
        self._status.setText(message + "\n" + self.tr("Details are in the log file."))

    # ----- closing -----

    def is_downloading(self) -> bool:
        return self._session.state is State.DOWNLOADING

    def shutdown(self) -> None:
        """Stop background work before the app closes. Partial files are kept."""
        if self._session.state is State.FETCHING:
            self._session.cancel()
        elif self._session.state is State.DOWNLOADING:
            self._session.request_stop()
        self._runner.wait(15)
