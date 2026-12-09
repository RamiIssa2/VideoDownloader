"""The first-run guide. The window is dimmed, the real page is shown with
example data, the part being explained is bright, and a speech bubble points at
it. It lives inside the main window, so it can't leave it, and it blocks every
click so that nothing behind it can be changed."""

import logging
import time

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from app.ui.guide.bubble import Bubble, Tag
from app.ui.guide.demo import DemoPages
from app.ui.help_content import GUIDE, KINDS, Section, Step
from app.ui.theme import COLORS, text_scale

log = logging.getLogger(__name__)

MARGIN = 12
GAP = 3
PAD = 6              # the bright part is a little larger than the target
NEAR = 36            # how far from the bubble's corner the triangle sits


class _Dim(QWidget):
    """Dims everything except the bright parts, and takes every click."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.holes: list[QRect] = []      # the bright parts
        self.frames: list[QRect] = []     # those that get a blue frame

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRect(QRectF(self.rect()))
        for hole in self.holes:
            cut = QPainterPath()
            cut.addRoundedRect(QRectF(hole), 6, 6)
            path = path.subtracted(cut)
        painter.fillPath(path, QColor(0, 0, 0, 175))
        painter.setPen(QPen(QColor(COLORS["accent"]), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for frame in self.frames:
            painter.drawRoundedRect(QRectF(frame).adjusted(1, 1, -1, -1), 6, 6)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        event.accept()


class GuideOverlay(QWidget):
    closed = Signal()

    def __init__(self, window: QWidget, area: QWidget,
                 sections: list[Section] | None = None,
                 nav: dict[str, QWidget] | None = None) -> None:
        """`area` is the part of the window where the pages are shown."""
        began = time.perf_counter()
        super().__init__(window)
        self._window = window
        self._area = area
        sections = GUIDE if sections is None else sections
        self._steps: list[tuple[Section, Step, int]] = [
            (section, step, index) for section in sections
            for index, step in enumerate(section.steps)]
        self.position = 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.demo = DemoPages()
        self.demo.nav = nav or {}
        self.stage = QWidget(self)                 # where the demo page sits
        column = QVBoxLayout(self.stage)
        column.setContentsMargins(0, 0, 0, 0)
        for page in self.demo.screens().values():
            column.addWidget(page)
            page.hide()
        self.dim = _Dim(self)
        self.bubble = Bubble(self)
        self.tags: list[Tag] = []
        self.bubble.close_button.clicked.connect(lambda _c=False: self.close_guide())
        self.bubble.skip_button.clicked.connect(lambda _c=False: self.skip_section())
        self.bubble.back_button.clicked.connect(lambda _c=False: self.go(-1))
        self.bubble.next_button.clicked.connect(lambda _c=False: self.go(1))
        window.installEventFilter(self)
        self.setGeometry(window.rect())
        # Keys must always reach the guide, even if the embedded popup grabs
        # the focus when it is shown.
        QApplication.instance().focusChanged.connect(self._focus_changed)
        log.info("Guide: pages built in %d ms", (time.perf_counter() - began) * 1000)

    def _focus_changed(self, _old, new) -> None:
        if new is not None and new is not self and self.stage.isAncestorOf(new):
            QTimer.singleShot(0, self.setFocus)

    # ----- showing -----

    def start(self) -> None:
        self.setGeometry(self._window.rect())
        began = time.perf_counter()
        self.show()
        self.raise_()
        self.setFocus()
        self.show_step(0)
        log.info("Guide: first step shown in %d ms",
                 (time.perf_counter() - began) * 1000)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 (Qt's name)
        if watched is self._window and event.type() == QEvent.Type.Resize:
            self.setGeometry(self._window.rect())
        return super().eventFilter(watched, event)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        self._settle()

    def _settle(self) -> None:
        self._place()
        for delay in (0, 60):                  # again once the layouts are done
            QTimer.singleShot(delay, self._place)

    def focusNextPrevChild(self, next_) -> bool:  # noqa: N802 (Qt's name)
        return True                            # Tab never leaves the guide

    # ----- steps -----

    def show_step(self, position: int) -> None:
        self.position = max(0, min(position, len(self._steps) - 1))
        section, step, index = self._steps[self.position]
        counter = self.tr("Step {} of {}").format(index + 1, len(section.steps))
        self.bubble.counter.setText(f"{self.tr(section.title)} · {counter}")
        # Larger text needs a wider bubble, or it grows too tall for its room.
        grow = max(1.0, 1 + (text_scale() - 1) * 4)
        width = int((step.width or Bubble.body_width) * grow)
        self.bubble.body_width = max(240, min(width, self.width() - 120))
        self.bubble.title.setText(self.tr(step.title))
        self.bubble.text.setText(self.tr(step.text))
        last = self.position == len(self._steps) - 1
        self.bubble.close_button.setText(self.tr("Close"))
        self.bubble.close_button.setVisible(not last)
        self.bubble.skip_button.setText(self.tr("Skip section"))
        self.bubble.skip_button.setVisible(self._next_section() is not None)
        self.bubble.back_button.setText(self.tr("Back"))
        self.bubble.back_button.setEnabled(self.position > 0)
        self.bubble.next_button.setText(self.tr("Done") if last else self.tr("Next"))
        for name, page in self.demo.screens().items():
            page.setVisible(name == step.screen)
        for tag in self.tags:
            tag.deleteLater()
        self.tags = []
        for mark in step.marks:
            tag = Tag(self)
            tag.label.setText(self.tr(mark.label))
            tag.show()
            self.tags.append(tag)
        self._settle()

    def go(self, direction: int) -> None:
        target = self.position + direction
        if target >= len(self._steps):
            self.close_guide()
        else:
            self.show_step(target)

    def _next_section(self) -> int | None:
        """The first step of the next section, if there is one."""
        current = self._steps[self.position][0]
        for index in range(self.position + 1, len(self._steps)):
            if self._steps[index][0] is not current:
                return index
        return None

    def skip_section(self) -> None:
        target = self._next_section()
        if target is not None:
            self.show_step(target)

    def close_guide(self) -> None:
        self._window.removeEventFilter(self)
        try:
            QApplication.instance().focusChanged.disconnect(self._focus_changed)
        except (RuntimeError, TypeError):
            pass
        self.hide()
        self.demo.close()
        self.closed.emit()
        self.deleteLater()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt's name)
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close_guide()
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.go(1)
        elif key == Qt.Key.Key_Left:
            self.go(-1)
        else:
            event.accept()                     # nothing reaches the pages

    # ----- layout -----

    def _rect_of(self, spots: list) -> QRect:
        """Where the spots are, in this widget's coordinates."""
        union = QRect()
        for spot in spots:
            widget, rect = spot if isinstance(spot, tuple) else (spot, None)
            area = rect if rect is not None else widget.rect()
            union = union.united(
                QRect(widget.mapTo(self._window, area.topLeft()), area.size()))
        return union

    def _place(self) -> None:
        """Put the demo page over the real one, then the bright parts, the
        bubble and the tags."""
        corner = self._area.mapTo(self._window, self._area.rect().topLeft())
        self.stage.setGeometry(QRect(corner, self._area.size()))
        self.dim.setGeometry(self.rect())
        self.stage.layout().activate()
        _section, step, _index = self._steps[self.position]
        self.demo.place_popup(self.stage, step.screen == "question")
        spots = self.demo.targets(step.target)
        if not spots:
            self.dim.holes, self.dim.frames = [], []
            self.dim.update()
            return
        self.demo.reveal(spots, step.pointer)
        hole = self._rect_of(spots).adjusted(-PAD, -PAD + 2, PAD, PAD - 2)
        holes, frames = [hole], [hole]
        marked = []
        for mark in step.marks:
            rect = self._rect_of(self.demo.targets(mark.target))
            area = rect.adjusted(-3, -3, 3, 3)
            if rect.isNull():
                marked.append(area)
            elif hole.contains(rect):
                # Inside the bright part: the tag touches its edge instead,
                # above it (pointer "down") or below it (pointer "up").
                edge = hole.top() if mark.pointer.startswith("down") else hole.bottom()
                marked.append(QRect(rect.x(), edge, rect.width(), 1))
            else:
                marked.append(area)
                holes.append(area)
                frames.append(area)
        self.dim.holes, self.dim.frames = holes, frames
        self.dim.update()
        self._place_pointed(self.bubble, hole, step.pointer)
        for tag, mark, area in zip(self.tags, step.marks, marked):
            self._place_pointed(tag, area, mark.pointer)
        self.dim.raise_()
        for tag in self.tags:
            tag.raise_()
        self.bubble.raise_()

    def _place_pointed(self, item, hole: QRect, kind: str) -> None:
        if kind not in KINDS:
            kind = "ul"
        item.fit(kind)
        w, h = item.width(), item.height()
        cx, cy = hole.center().x(), hole.center().y()
        if kind == "ul":
            x, y = hole.right() + GAP, hole.bottom() + GAP
        elif kind == "ur":
            x, y = hole.left() - GAP - w, hole.bottom() + GAP
        elif kind == "dl":
            x, y = hole.right() + GAP, hole.top() - GAP - h
        elif kind == "dr":
            x, y = hole.left() - GAP - w, hole.top() - GAP - h
        else:
            side = kind.split("_")[0]
            near = kind.split("_")[1] if "_" in kind else ""
            if side in ("up", "down"):
                y = hole.bottom() + GAP if side == "up" else hole.top() - GAP - h
                x = (cx - w // 2 if not near
                     else cx - NEAR if near == "left" else cx + NEAR - w)
            else:
                x = hole.right() + GAP if side == "left" else hole.left() - GAP - w
                y = cy - h // 2
        bounds = self.rect().adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        x = max(bounds.left(), min(x, bounds.right() - w))
        y = max(bounds.top(), min(y, bounds.bottom() - h))
        item.setGeometry(x, y, w, h)
        item.tip = QPointF(cx - x, cy - y)
        item.update()
