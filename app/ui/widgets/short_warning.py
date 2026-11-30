"""A short warning with a "See more" / "See less" text link for the details."""

import html

from PySide6.QtCore import Qt

from app.ui.theme import DARK
from app.ui.widgets.common import WrapLabel


class ShortWarning(WrapLabel):
    def __init__(self, short: str, details: str, object_name: str = "warning") -> None:
        super().__init__()
        self._short = short
        self._details = details
        self.expanded = False
        self.setObjectName(object_name)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setWordWrap(True)
        # The link works with the mouse and with Tab + Enter.
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.linkActivated.connect(lambda _link: self.set_expanded(not self.expanded))
        self._render()

    def set_text(self, short: str, details: str) -> None:
        self._short, self._details = short, details
        self.set_expanded(False)

    def set_expanded(self, expanded: bool) -> None:
        self.expanded = expanded
        self._render()

    def _render(self) -> None:
        text = html.escape(self._short).replace("\n", "<br>")
        if not self._details:
            self.setText(text)
            return
        if self.expanded:
            details = html.escape(self._details).replace("\n", "<br>")
            text += "<br><br>" + details + "<br>"
        label = self.tr("See less") if self.expanded else self.tr("See more")
        self.setText(
            f'{text} <a href="toggle" style="color:{DARK["accent_hover"]}; '
            f'text-decoration:none; font-weight:600">{html.escape(label)}</a>')
