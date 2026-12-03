"""A drop-down list whose items follow the style sheet (hover colour and so on)."""

from PySide6.QtWidgets import QComboBox, QStyledItemDelegate


class Choice(QComboBox):
    def __init__(self) -> None:
        super().__init__()
        # Qt's default item drawing ignores the style sheet's item rules.
        self.setItemDelegate(QStyledItemDelegate(self))
