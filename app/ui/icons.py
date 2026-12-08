"""The app's own small icons, drawn in code so they match the theme.

Website badges are simple labels of our own, not websites' logos, and nothing is
downloaded for them.
"""

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

from app.ui.theme import COLORS, notifier

_SIZE = 40  # drawn large, then scaled down, so edges stay smooth


def _points(*pairs) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in pairs])


def _draw(paint) -> QIcon:
    pixmap = QPixmap(_SIZE, _SIZE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(COLORS["text"]), 3.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    paint(painter)
    painter.end()
    return QIcon(pixmap)


def _fill(painter) -> None:
    painter.setBrush(QColor(COLORS["text"]))


def _cancel(p) -> None:
    p.drawLine(QPointF(11, 11), QPointF(29, 29))
    p.drawLine(QPointF(29, 11), QPointF(11, 29))


def _pause(p) -> None:
    _fill(p)
    p.drawRect(QRectF(12, 10, 4, 20))
    p.drawRect(QRectF(24, 10, 4, 20))


def _resume(p) -> None:
    _fill(p)
    p.drawPolygon(_points((13, 9), (31, 20), (13, 31)))


def _retry(p) -> None:
    # A circle with a gap; angles are in 1/16 of a degree.
    p.drawArc(QRectF(9, 9, 22, 22), 60 * 16, 290 * 16)
    _fill(p)
    p.drawPolygon(_points((22, 6), (32, 11), (23, 16)))


def _folder(p) -> None:
    p.drawPolygon(_points(
        (6, 11), (16, 11), (20, 15), (34, 15), (34, 31), (6, 31)))


def _delete(p) -> None:
    p.drawLine(QPointF(8, 12), QPointF(32, 12))
    p.drawPolyline(_points((15, 12), (16, 7), (24, 7), (25, 12)))
    p.drawPolyline(_points((11, 12), (13, 33), (27, 33), (29, 12)))
    p.drawLine(QPointF(17, 18), QPointF(17, 27))
    p.drawLine(QPointF(23, 18), QPointF(23, 27))


def _open(p) -> None:
    """A box with an arrow leaving it (not a triangle, which means Resume)."""
    p.drawPolyline(_points((18, 10), (8, 10), (8, 32), (30, 32), (30, 22)))
    p.drawLine(QPointF(19, 21), QPointF(32, 8))
    p.drawPolyline(_points((23, 8), (32, 8), (32, 17)))


def _info(p) -> None:
    """A circle with an "i"."""
    p.drawEllipse(QRectF(7, 7, 26, 26))
    p.drawLine(QPointF(20, 18), QPointF(20, 28))
    _fill(p)
    p.drawEllipse(QRectF(18.2, 11.2, 3.6, 3.6))


def _youtube(p) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(COLORS["border"]))
    p.drawRoundedRect(QRectF(2, 7, 36, 26), 6, 6)
    p.setPen(QColor(COLORS["text"]))
    font = p.font()
    font.setPixelSize(18)
    font.setBold(True)
    p.setFont(font)
    p.drawText(QRectF(2, 7, 36, 26), Qt.AlignmentFlag.AlignCenter, "YT")


def _web(p) -> None:
    """A globe."""
    p.setPen(QPen(QColor(COLORS["muted"]), 2.5))
    p.drawEllipse(QRectF(7, 7, 26, 26))
    p.drawEllipse(QRectF(15, 7, 10, 26))
    p.drawLine(QPointF(7, 20), QPointF(33, 20))


_ICONS = {
    "cancel": _cancel, "pause": _pause, "resume": _resume, "retry": _retry,
    "folder": _folder, "delete": _delete, "open": _open, "info": _info,
    "youtube": _youtube, "web": _web,
}


@lru_cache(maxsize=None)
def icon(name: str) -> QIcon:
    """Call only after the QApplication exists."""
    return _draw(_ICONS.get(name, _web))


notifier.changed.connect(icon.cache_clear)     # drawn again in the new colours
