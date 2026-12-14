"""All colors and styles live here, so themes are easy to change or add."""

from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QProxyStyle, QStyle

# Small images the style sheet needs. Qt wants forward slashes, and picks the
# "@2x" versions by itself on scaled displays.
_ASSETS = (Path(__file__).parent / "assets").as_posix()

DARK = {
    "window": "#1e1f22", "sidebar": "#17181a", "field": "#2b2d31",
    "border": "#3f4147", "text": "#e3e5e8", "muted": "#9a9da3",
    "accent": "#3b82f6", "accent_hover": "#5a97f7", "button": "#35373c",
    "warning": "#f0b35a", "warning_soft": "#f7d6a3", "error": "#e5736b",
    "paused": "#6e727a", "hover": "#41444b",
    "line": "#2c2e33", "row_hover": "#25272b",
    "scroll": "#52555c", "scroll_hover": "#767a83",
    "group_tint": "#25272c", "group_head": "#2f3238", "nav": "#1b1c1f",
}

LIGHT = {
    "window": "#f5f6f8", "sidebar": "#e4e7ec", "field": "#ffffff",
    "border": "#c8ccd4", "text": "#1f2328", "muted": "#5d6570",
    "accent": "#2563eb", "accent_hover": "#1d4ed8", "button": "#e8eaef",
    "warning": "#7a4600", "warning_soft": "#a8690f", "error": "#c0362c",
    "paused": "#9aa1ab", "hover": "#dde1e8",
    "line": "#dcdfe5", "row_hover": "#eceff4",
    "scroll": "#b6bbc4", "scroll_hover": "#8d939d",
    "group_tint": "#edeff3", "group_head": "#e0e4eb", "nav": "#eceef2",
}

# The colours in use now. Code that paints by itself reads this when it paints,
# so a change of theme shows at once.
COLORS: dict[str, str] = dict(DARK)

SIZES = {"small": 9, "normal": 10, "large": 11}        # the text size, in points
THEMES = ("dark", "light", "system")


class _Notifier(QObject):
    """Tells the widgets that draw their own colours (or icons) to redraw."""
    changed = Signal()


notifier = _Notifier()
_state = {"mode": "dark", "size": "normal", "connected": False, "styled": False}

_TEMPLATE = """
QWidget {{ background: {window}; color: {text}; font-size: {size}pt; }}
QLabel, QToolButton {{ background: transparent; }}
QLabel#pageTitle {{ font-size: {title}pt; font-weight: 600; }}
QLabel#sectionTitle {{ font-size: {heading}pt; font-weight: 600; margin-top: 10px; }}
QLabel#videoTitle {{ font-weight: 600; }}
QLabel#muted {{ color: {muted}; }}
QLabel#warning {{ color: {warning}; }}
QLabel#warningSoft {{ color: {warning_soft}; }}
QWidget#warningBox {{ background: transparent; }}
QFrame#warningDetails {{ background: transparent; border: none;
    border-left: 3px solid {muted}; margin-left: 2px; }}
QFrame#warningDetails[kind="warning"] {{ border-left: 3px solid {warning_soft}; }}
QFrame#settingRow {{ background: transparent; border: none;
    border-bottom: 1px solid {line}; }}
QFrame#settingRow:hover {{ background: {row_hover}; }}
QFrame#settingRow QLabel, QFrame#settingRow QCheckBox,
QFrame#settingRow QSlider {{ background: transparent; }}
QFrame#settingRow QCheckBox::indicator {{ width: 16px; height: 16px; border: 2px solid {muted};
    border-radius: 4px; background: {field}; }}
QLabel#popupCard {{ background: {field}; color: {text}; border: 1px solid {border};
    border-radius: 6px; padding: 10px 12px; }}
QFrame#settingRow QCheckBox::indicator:hover {{ border-color: {accent_hover}; }}
QFrame#settingRow QCheckBox::indicator:disabled {{ background: {border}; border-color: {border}; }}
QFrame#settingRow QCheckBox::indicator:checked {{ background: {accent}; border-color: {accent};
    image: url({assets}/check.svg); }}
QSlider::groove:horizontal {{ height: 4px; background: {border}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 10px; height: 10px; margin: -6px 0;
    border: 3px solid {accent}; border-radius: 8px; background: {text}; }}
QSlider::handle:horizontal:hover {{ border-color: {accent_hover}; }}
QWidget#floating {{ background: transparent; }}
QWidget#card, QLabel#toast {{ background: {field}; border: 1px solid {border};
    border-radius: 8px; }}
QLabel#toast {{ padding: 10px 14px; color: {warning}; }}
QFrame#sidebar {{ background: {sidebar}; }}
QFrame#sidebar QPushButton {{ background: transparent; border: none;
    text-align: left; padding: 10px 14px; border-radius: 6px; }}
QLabel#updateDot {{ background: {accent}; border-radius: 3px; }}
QFrame#sidebar QPushButton:hover {{ background: {button}; }}
QFrame#sidebar QPushButton:checked {{ background: {field}; color: {accent}; }}
QListWidget#sectionNav {{ background: {nav}; border: none; padding: 14px 8px;
    outline: none; }}
QListWidget#sectionNav::item {{ padding: 9px 12px; border-radius: 6px; }}
QListWidget#sectionNav::item:hover {{ background: {button}; }}
QListWidget#sectionNav::item:selected {{ background: {field}; color: {accent}; }}
QLineEdit, QComboBox {{ background: {field}; border: 1px solid {border};
    border-radius: 6px; padding: 7px 9px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: {muted}; }}
QComboBox {{ padding-right: 30px; }}
QComboBox::drop-down {{ subcontrol-origin: border; subcontrol-position: center right;
    width: 28px; border: none; background: transparent; }}
QComboBox::down-arrow {{ image: url("{assets}/arrow_down.png");
    width: 12px; height: 8px; }}
QComboBox::down-arrow:disabled {{ image: url("{assets}/arrow_down_disabled.png"); }}
QComboBox#dropUp::down-arrow {{ image: url("{assets}/arrow_up.png"); }}
QComboBox#dropUp::down-arrow:disabled {{ image: url("{assets}/arrow_up_disabled.png"); }}
QComboBoxPrivateContainer {{ background: {field}; border: 1px solid {border};
    border-radius: 6px; }}
QComboBox QAbstractItemView {{ background: {field}; border: none; outline: 0;
    padding: 4px; selection-background-color: {hover}; selection-color: {text}; }}
QComboBox QAbstractItemView::item {{ background: transparent; min-height: 24px;
    padding: 2px 8px; border-radius: 4px; }}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{ background: {hover}; }}
QPushButton {{ background: {button}; border: 1px solid {border};
    border-radius: 6px; padding: 7px 16px; }}
QPushButton:hover {{ border-color: {accent}; }}
QPushButton:disabled {{ color: {muted}; border-color: {border}; }}
QPushButton#primary {{ background: {accent}; border-color: {accent}; color: white; }}
QPushButton#primary:hover {{ background: {accent_hover}; }}
QPushButton#primary:disabled {{ background: {button}; border-color: {border};
    color: {muted}; }}
QToolButton {{ border: none; padding: 4px 0; }}
QLabel#tip {{ background: {accent}; color: white; border-radius: 6px;
    padding: 8px 12px; }}
QProgressBar {{ background: {field}; border: none; border-radius: 5px;
    min-height: 10px; max-height: 10px; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 5px; }}
QFrame#filterPanel {{ background: {field}; border: 1px solid {border};
    border-radius: 8px; }}
QFrame#filterPanel QLabel, QFrame#filterPanel QCheckBox {{ background: transparent; }}
QFrame#filterPanel QCheckBox {{ margin-left: 14px; }}
QFrame#filterPanel QCheckBox:hover {{ color: {accent_hover}; }}
QFrame#filterPanel QCheckBox#filterKeep {{ margin-left: 0; }}
QScrollBar:vertical {{ background: transparent; width: 14px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 14px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {scroll}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:horizontal {{ background: {scroll}; border-radius: 4px; min-width: 30px; }}
QScrollBar::handle:hover {{ background: {scroll_hover}; }}
QScrollBar::handle:pressed {{ background: {accent}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QWidget#groupHeader QLabel {{ background: transparent; }}
QLabel#groupTitle {{ font-weight: 600; }}
QScrollArea#playlistList {{ border: 1px solid {border}; border-radius: 8px; }}
QPushButton#moreLink {{ background: transparent; border: none; padding: 0;
    color: {muted}; text-decoration: underline; text-align: left; }}
QPushButton#moreLink:hover {{ color: {text}; }}
QPushButton#quiet {{ background: transparent; color: {muted}; }}
QPushButton#quiet:hover {{ color: {text}; }}
QTableWidget {{ background: {window}; border: none;
    selection-background-color: {field}; selection-color: {text}; }}
QTableWidget::item {{ border-bottom: 1px solid {button}; padding: 0 6px; }}
QHeaderView::section {{ background: {window}; color: {muted}; border: none;
    border-bottom: 1px solid {border}; padding: 6px; }}
QToolButton#rowButton {{ border-radius: 6px; padding: 5px; }}
QToolButton#rowButton:hover {{ background: {button}; }}
QToolButton#rowButton:focus {{ border: 1px solid {accent}; }}
QPushButton#errorLink {{ background: transparent; border: none; padding: 0;
    color: {warning}; font-weight: 600; text-decoration: underline; }}
"""


class _ListStyle(QProxyStyle):
    """Fusion, but drop-down lists open below the box like an ordinary list.
    Qt's other way (a menu over the box) ignores the style sheet's colours."""

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.StyleHint.SH_ComboBox_Popup:
            return 0
        return super().styleHint(hint, option, widget, returnData)


def text_scale() -> float:
    """The text size now, compared with Normal (1.0)."""
    return SIZES[_state["size"]] / SIZES["normal"]


def _wants_dark(app: QApplication, mode: str) -> bool:
    """Tell Qt (and Windows, for the title bar) which scheme is wanted. System
    follows Windows."""
    hints = app.styleHints()
    if mode == "system":
        hints.setColorScheme(Qt.ColorScheme.Unknown)
        return hints.colorScheme() != Qt.ColorScheme.Light
    dark = mode != "light"
    hints.setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light)
    return dark


def _system_changed(app: QApplication) -> None:
    if _state["mode"] != "system":
        return
    dark = app.styleHints().colorScheme() != Qt.ColorScheme.Light
    if dark != (COLORS["window"] == DARK["window"]):
        apply_theme(app, "system", _state["size"])


def apply_theme(app: QApplication, mode: str = "dark",
                size: str = "normal") -> None:
    """mode: dark, light or system; size: small, normal or large. Can be called
    again at any time: the whole window changes at once."""
    mode = mode if mode in THEMES else "dark"
    size = size if size in SIZES else "normal"
    _state["mode"], _state["size"] = mode, size
    if not _state["styled"]:
        _state["styled"] = True
        app.setStyle(_ListStyle("Fusion"))
    dark = _wants_dark(app, mode)
    COLORS.clear()
    COLORS.update(DARK if dark else LIGHT)
    points = SIZES[size]
    app.setStyleSheet(_TEMPLATE.format(
        **COLORS, assets=_ASSETS, size=points, title=points + 8,
        heading=points + 2))
    if not _state["connected"]:
        _state["connected"] = True
        app.styleHints().colorSchemeChanged.connect(
            lambda _scheme: _system_changed(app))
    notifier.changed.emit()
