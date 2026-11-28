"""Link field with Get details, plus Cancel while details are loading."""

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget


class LinkBar(QWidget):
    def __init__(self, placeholder: str) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.link = QLineEdit()
        self.link.setPlaceholderText(placeholder)
        self.fetch = QPushButton(self.tr("Get details"))
        self.fetch.setObjectName("primary")
        self.cancel_fetch = QPushButton(self.tr("Cancel"))
        layout.addWidget(QLabel(self.tr("Link")))
        layout.addWidget(self.link, 1)
        layout.addWidget(self.fetch)
        layout.addWidget(self.cancel_fetch)
