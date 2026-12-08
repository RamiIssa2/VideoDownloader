"""The speech bubble of the guide.

Pointer kinds (where the target is, seen from the bubble):
  corner: ul, ur, dl, dr - the bubble's own square corner touches the target
  edge, centred: up, down, left, right - a small triangle on that side
  edge, near a corner: up_left, up_right, down_left, down_right
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app.ui.help_content import CORNERS, EDGES
from app.ui.theme import COLORS
from app.ui.widgets.common import WrapLabel

TAIL = 12           # length of the triangle
TAIL_HALF = 10      # half of its base
BODY_WIDTH = 340
RADIUS = 10
PAD_X, PAD_Y = 16, 12


def _facing(kind: str) -> str:
    """The side that carries the triangle."""
    return kind.split("_")[0] if kind in EDGES else ""


class Pointed(QWidget):
    """A rounded box with a pointer; the drawing is shared by the big bubble
    and the small tags."""

    pad = (PAD_X, PAD_Y)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.kind = "ul"
        self.tip = QPointF(0, 0)       # triangle tip, in this widget's coordinates
        self._column = QVBoxLayout(self)

    def _width_for(self) -> int:
        return BODY_WIDTH

    def _margins(self, kind: str) -> tuple[int, int, int, int]:
        """Room for the triangle: left, top, right, bottom."""
        side = _facing(kind)
        # "up": the target is above, so the triangle is on the top edge.
        return (TAIL if side == "left" else 0, TAIL if side == "up" else 0,
                TAIL if side == "right" else 0, TAIL if side == "down" else 0)

    def fit(self, kind: str) -> None:
        """Settle the size for this pointer kind."""
        self.kind = kind
        left, top, right, bottom = self._margins(kind)
        px, py = self.pad
        self._column.setContentsMargins(px + left, py + top, px + right, py + bottom)
        self._column.activate()
        width = self._width_for() + left + right
        self.setFixedWidth(width)
        height = (self._column.heightForWidth(width)
                  if self._column.hasHeightForWidth() else -1)
        self.setFixedHeight(height if height > 0 else self._column.sizeHint().height())


    # ----- drawing -----

    @staticmethod
    def _body(rect: QRectF, square: str) -> QPainterPath:
        """A rounded rectangle; the corner named by `square` ("ul", "ur", "dl"
        or "dr") stays square."""
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        r = RADIUS
        tl = 0 if square == "ul" else r
        tr = 0 if square == "ur" else r
        bl = 0 if square == "dl" else r
        br = 0 if square == "dr" else r
        path = QPainterPath()
        path.moveTo(x + tl, y)
        path.lineTo(x + w - tr, y)
        if tr:
            path.arcTo(x + w - 2 * tr, y, 2 * tr, 2 * tr, 90, -90)
        path.lineTo(x + w, y + h - br)
        if br:
            path.arcTo(x + w - 2 * br, y + h - 2 * br, 2 * br, 2 * br, 0, -90)
        path.lineTo(x + bl, y + h)
        if bl:
            path.arcTo(x, y + h - 2 * bl, 2 * bl, 2 * bl, 270, -90)
        path.lineTo(x, y + tl)
        if tl:
            path.arcTo(x, y, 2 * tl, 2 * tl, 180, -90)
        path.closeSubpath()
        return path

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, top, right, bottom = self._margins(self.kind)
        body = QRectF(left + 1, top + 1, self.width() - left - right - 2,
                      self.height() - top - bottom - 2)
        if self.kind in CORNERS:
            path = self._body(body, self.kind)
        else:
            path = self._body(body, "")
            path = path.united(self._triangle(body))
        painter.setBrush(QColor(COLORS["field"]))
        painter.setPen(QPen(QColor(COLORS["accent"]), 2))
        painter.drawPath(path)

    def _triangle(self, body: QRectF) -> QPainterPath:
        side = _facing(self.kind)
        margin = RADIUS + TAIL_HALF + 2
        tip = self.tip
        tail = QPainterPath()
        if side in ("up", "down"):
            x = min(max(tip.x(), body.left() + margin), body.right() - margin)
            y = body.top() if side == "up" else body.bottom()
            tail.moveTo(x - TAIL_HALF, y)
            tail.lineTo(x, y + (-TAIL if side == "up" else TAIL))
            tail.lineTo(x + TAIL_HALF, y)
        else:
            y = min(max(tip.y(), body.top() + margin), body.bottom() - margin)
            x = body.left() if side == "left" else body.right()
            tail.moveTo(x, y - TAIL_HALF)
            tail.lineTo(x + (-TAIL if side == "left" else TAIL), y)
            tail.lineTo(x, y + TAIL_HALF)
        tail.closeSubpath()
        return tail


class Bubble(Pointed):
    body_width = BODY_WIDTH            # a step may ask for a wider, lower bubble

    def _width_for(self) -> int:
        return self.body_width

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._column.setSpacing(6)
        top = QHBoxLayout()
        self.counter = QLabel("")
        self.counter.setObjectName("muted")
        top.addWidget(self.counter)
        top.addStretch(1)
        self.skip_button = QPushButton("")
        self.skip_button.setObjectName("quiet")
        top.addWidget(self.skip_button)
        self._column.addLayout(top)
        self.title = QLabel("")
        self.title.setObjectName("videoTitle")
        self._column.addWidget(self.title)
        self.text = WrapLabel()
        self.text.setWordWrap(True)
        self._column.addWidget(self.text)
        row = QHBoxLayout()
        self.close_button = QPushButton("")
        self.back_button = QPushButton("")
        self.next_button = QPushButton("")
        self.next_button.setObjectName("primary")
        for button in (self.close_button, self.skip_button, self.back_button,
                       self.next_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        row.addWidget(self.close_button)
        row.addStretch(1)
        row.addWidget(self.back_button)
        row.addWidget(self.next_button)
        self._column.addLayout(row)



class Tag(Pointed):
    """A small label that names one part (Pause, Cancel...)."""

    pad = (10, 5)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.label = QLabel("")
        self.label.setObjectName("videoTitle")
        self._column.addWidget(self.label)

    def _width_for(self) -> int:
        return self.label.sizeHint().width() + 2 * self.pad[0]
