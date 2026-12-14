"""A short warning with a "See more" / "See less" text link. The details open
under it with a bar on their left, so they look attached to the warning."""

import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget

from app.ui.theme import COLORS, notifier
from app.ui.widgets.common import WrapLabel, flush_layouts


class ShortWarning(QWidget):
    linkActivated = Signal(str)  # noqa: N815 (like QLabel's)

    def __init__(self, short: str, details: str, object_name: str = "warning") -> None:
        super().__init__()
        self.setObjectName("warningBox")
        self._short = short
        self._details = details
        self.expanded = False
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(4)

        self.label = WrapLabel()
        self.label.setObjectName(object_name)
        self.label.setTextFormat(Qt.TextFormat.RichText)
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        # The link works with the mouse and with Tab + Enter.
        self.label.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        # Tab reaches the link; a click does not give the text the focus (a
        # focused text that changes size may ask its scroll area to move).
        self.label.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.label.linkActivated.connect(self._toggle)
        column.addWidget(self.label)

        self.frame = QFrame()                 # the bar on the left
        self.frame.setObjectName("warningDetails")
        # The bar and the text take the colour of the warning itself.
        self.frame.setProperty("kind", object_name or "plain")
        inside = QVBoxLayout(self.frame)
        inside.setContentsMargins(10, 0, 0, 0)
        self.details_label = WrapLabel()
        # the details are a lighter shade of the warning's colour
        self.details_label.setObjectName(
            "warningSoft" if object_name == "warning" else object_name)
        self.details_label.setWordWrap(True)
        self.details_label.setAlignment(
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.details_label.setTextFormat(Qt.TextFormat.RichText)   # same look as the first line
        inside.addWidget(self.details_label)
        column.addWidget(self.frame)
        # Extra height (for a moment after it closes) goes here, not into the
        # texts, which would drift to the middle of it and jump.
        column.addStretch(1)
        self._render()
        notifier.changed.connect(self._render)      # the link's colour

    def _toggle(self, link: str) -> None:
        self.set_expanded(not self.expanded)
        self.linkActivated.emit(link)

    def set_text(self, short: str, details: str, keep_expanded: bool = False) -> None:
        if (short, details) == (self._short, self._details):
            return                  # the same text again: stay open or closed
        self._short, self._details = short, details
        if not keep_expanded:
            self.set_expanded(False)
        else:
            self._render()

    def set_expanded(self, expanded: bool) -> None:
        self.expanded = expanded
        self._render()

    def _render(self) -> None:
        text = html.escape(self._short).replace("\n", "<br>")
        show = bool(self._details) and self.expanded
        # The text first, then show the frame: one round, not two.
        self.details_label.setText(
            html.escape(self._details).replace("\n", "<br>") if show else "")
        self.frame.setVisible(show)
        if not self._details:
            self.label.setText(text)
            return
        name = self.tr("See less") if self.expanded else self.tr("See more")
        self.label.setText(
            f'{text} <a href="toggle" style="color:{COLORS["accent_hover"]}; '
            f'text-decoration:none; font-weight:600">{html.escape(name)}</a>')
        if self.isVisible():
            flush_layouts()
