"""The title bar of a page (it stays in place while the page scrolls) and the
spacing shared by the pages' sections."""

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

INDENT = 18          # a section's content sits under its title
SECTION_GAP = 24     # extra space before each section but the first
BODY_SPACING = 6     # space between the settings of a section


class PageHeader(QWidget):
    """The page title on the left and, if given, one widget (a button) on the
    right."""

    def __init__(self, title: str, right: QWidget | None = None) -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(28, 22, 28, 8)
        self.title = QLabel(title)
        self.title.setObjectName("pageTitle")
        row.addWidget(self.title)
        row.addStretch(1)
        if right is not None:
            row.addWidget(right)


def add_section(layout: QVBoxLayout, title: str, first: bool,
                max_width: int = 0, spacing: int = BODY_SPACING,
                indent_right: bool = False) -> tuple[QLabel, QVBoxLayout]:
    """Add a section title to `layout`; returns the title and the layout for
    the section's content, which is indented under it."""
    if not first:
        layout.addSpacing(SECTION_GAP)
    label = QLabel(title)
    label.setObjectName("sectionTitle")
    layout.addWidget(label)
    holder = QWidget()
    if max_width:
        holder.setMaximumWidth(max_width)
    body = QVBoxLayout(holder)
    body.setContentsMargins(0 if indent_right else INDENT, 0,
                            INDENT if indent_right else 0, 0)
    body.setSpacing(spacing)
    layout.addWidget(holder)
    return label, body
