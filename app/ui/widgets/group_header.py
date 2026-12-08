"""The header row of a playlist in the Downloads list: an arrow that folds the
videos, the playlist name, how many are finished, a small overall bar and
"Cancel remaining"."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from app.ui.theme import COLORS
from app.ui.widgets.elided_label import ElidedLabel
from app.ui.widgets.group_paint import HEADER_LINE_WIDTH, GroupPainted

_STEPS = 1000


class GroupHeader(GroupPainted):
    toggled = Signal()
    cancel_requested = Signal()

    def __init__(self, cancel_text: str) -> None:
        super().__init__()
        self.set_group(COLORS["group_head"], HEADER_LINE_WIDTH, COLORS["accent_hover"])
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 12, 0)
        layout.setSpacing(10)
        self.arrow = QToolButton()
        self.arrow.setObjectName("rowButton")
        self.arrow.setAutoRaise(True)
        self.arrow.clicked.connect(lambda _checked=False: self.toggled.emit())
        layout.addWidget(self.arrow)
        self.title = ElidedLabel("")
        self.title.setObjectName("groupTitle")
        self.title.clicked.connect(self.toggled)
        self.title.setSizePolicy(QSizePolicy.Policy.Expanding,
                                 QSizePolicy.Policy.Preferred)
        layout.addWidget(self.title, 1)
        self.summary = QLabel()
        self.summary.setObjectName("muted")
        layout.addWidget(self.summary)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedSize(130, 6)
        self.bar.setRange(0, _STEPS)
        layout.addWidget(self.bar)
        self.cancel = QPushButton(cancel_text)
        self.cancel.setObjectName("quiet")
        self.cancel.clicked.connect(lambda _checked=False: self.cancel_requested.emit())
        layout.addWidget(self.cancel)

    def show_group(self, title: str, summary: str, percent: float,
                   can_cancel: bool, collapsed: bool, tooltip: str) -> None:
        self.arrow.setText("▸" if collapsed else "▾")
        self.arrow.setAccessibleName(tooltip)
        self.arrow.setToolTip(tooltip)
        self.title.setText(title)
        self.title.setToolTip(title)
        self.summary.setText(summary)
        self.bar.setValue(int(percent * _STEPS / 100))
        self.cancel.setVisible(can_cancel)
