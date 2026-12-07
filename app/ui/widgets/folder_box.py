"""A dropdown of the folders used last, showing the chosen folder."""

from PySide6.QtCore import Signal

from app.ui.widgets.choice import Choice


MAX_SHOWN = 5


class FolderBox(Choice):
    """Shows one folder. The list holds the recent folders; "Browse" next to it
    picks any other. `picked` is emitted only when the person picks from the
    list, not when the program sets the folder."""

    picked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self._recent: list[str] = []
        self._current = ""
        self.activated.connect(self._on_activated)

    def text(self) -> str:
        return self._current

    def setText(self, folder: str) -> None:  # noqa: N802 (like QLineEdit)
        self._current = folder
        self._fill()

    def set_recent(self, folders: list[str]) -> None:
        self._recent = list(folders)
        self._fill()

    def _fill(self) -> None:
        """The chosen folder first if it isn't one of the recent ones."""
        folders = list(self._recent)
        if self._current and self._current.casefold() not in (
                f.casefold() for f in folders):
            folders.insert(0, self._current)
        folders = folders[:MAX_SHOWN]           # the chosen one stays; never six
        self.blockSignals(True)
        self.clear()
        for folder in folders:
            self.addItem(folder, folder)
        self.setCurrentIndex(max(0, self.findData(self._current)))
        self.blockSignals(False)

    def _on_activated(self, index: int) -> None:
        folder = self.itemData(index)
        if folder:
            self._current = folder
            self.picked.emit(folder)
