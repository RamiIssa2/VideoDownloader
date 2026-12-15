"""Gives Qt the translations of app.i18n for every self.tr("...") text."""

from PySide6.QtCore import QTranslator

from app import i18n


class DictTranslator(QTranslator):
    def isEmpty(self) -> bool:  # noqa: N802 (Qt's name)
        return False

    def translate(self, context, sourceText, disambiguation=None, n=-1) -> str:  # noqa: N803
        return i18n.lookup(sourceText) or sourceText
