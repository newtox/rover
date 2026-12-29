from pathlib import Path
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from ..accents import DEFAULT_ACCENT, accent_colors

RESOURCES = (Path(__file__).resolve().parent.parent / "resources").as_posix()

THEMES = {
    "dark": {
        "window": "#17181f",
        "base": "#1f2029",
        "alt": "#242531",
        "card": "#1d1e27",
        "text": "#ececf3",
        "muted": "#9c9db0",
        "border": "#33354a",
        "field": "#4b4e6a",
        "button": "#272838",
        "green": "#2fd08a",
        "amber": "#ffb547",
        "danger": "#ef4b5c",
        "selected": "#ffffff",
    },
    "light": {
        "window": "#f3f4fb",
        "base": "#ffffff",
        "alt": "#f7f7fd",
        "card": "#ffffff",
        "text": "#1c1d29",
        "muted": "#6b6d80",
        "border": "#dcdeec",
        "field": "#c4c6dc",
        "button": "#ffffff",
        "green": "#1fa86c",
        "amber": "#e0920f",
        "danger": "#e03e50",
        "selected": "#1c1d29",
    },
}

COLORS = {**THEMES["dark"], **accent_colors(DEFAULT_ACCENT, "dark")}

STYLE = Template("""
QMainWindow, QDialog { background: $window; }
QWidget { color: $text; font-size: 10pt; }
QScrollArea, QScrollArea > QWidget > QWidget { background: $window; border: none; }
QLabel { background: transparent; }
QLabel#sub { color: $muted; font-size: 8pt; }
QLabel#panelTitle { font-size: 14pt; font-weight: 800; }
QLabel#warn { color: $amber; }
QLabel#status { color: $muted; }

QPushButton { background: $button; color: $text; border: 1px solid $border; border-radius: 9px;
    padding: 5px 10px; min-height: 18px; }
QPushButton:hover { border-color: $accent; background: $hover; }
QPushButton:pressed { background: $accent; color: white; }
QPushButton:disabled { color: $muted; }
QPushButton#primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $accent, stop:1 $accent2);
    color: white; border: none; font-weight: 700; padding: 7px 18px; }
QPushButton#primary:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $bright, stop:1 $bright2); }
QPushButton#tool { font-weight: 600; padding: 6px 14px; }
QToolBar { background: $window; border: none; padding: 6px 10px 2px 10px; spacing: 8px; }
QToolBar QToolButton { background: $button; color: $text; border: 1px solid $border; border-radius: 9px;
    padding: 6px 12px; font-weight: 600; }
QToolBar QToolButton:hover { border-color: $accent; background: $hover; }
QToolBar QToolButton:pressed { background: $accent; color: white; }
QToolBar QToolButton#qt_toolbar_ext_button { padding: 2px; min-width: 18px; }
QStatusBar { background: $window; color: $muted; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: $muted; font-size: 8.5pt; padding: 0 6px; }

QToolButton { background: $button; color: $text; border: 1px solid $border; border-radius: 8px; padding: 3px 9px; }
QToolButton:hover { border-color: $accent; background: $hover; }
QToolButton:pressed { background: $accent; color: white; }

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background: $base; color: $text; border: 1px solid $border;
    border-radius: 8px; padding: 4px 8px; selection-background-color: $accent; }
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover { border-color: $field; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: $accent; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox::down-arrow { image: url($res/chevron-down.svg); width: 10px; height: 10px; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {
    border: none; width: 16px; background: transparent; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url($res/chevron-up.svg); width: 9px; height: 9px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url($res/chevron-down.svg); width: 9px; height: 9px; }
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover,
QDoubleSpinBox::down-button:hover { background: $hover; border-radius: 4px; }
QComboBox QAbstractItemView { background: $base; color: $text; border: 1px solid $border; padding: 4px;
    selection-background-color: $accent; selection-color: white; outline: 0; }
QComboBox QAbstractItemView::item { min-height: 24px; padding: 2px 6px; }
QComboBox QAbstractItemView::item:hover { background: $hover; }

QCheckBox { spacing: 8px; }
QCheckBox::indicator, QListWidget::indicator { width: 16px; height: 16px; border-radius: 5px;
    border: 1px solid $border; background: $base; }
QCheckBox::indicator:hover, QListWidget::indicator:hover { border-color: $accent; }
QCheckBox::indicator:checked, QListWidget::indicator:checked { background: $accent; border-color: $accent; }

QListWidget { background: $base; color: $text; border: 1px solid $border; border-radius: 12px; padding: 4px;
    outline: 0; }
QListWidget::item { padding: 6px; border-radius: 8px; }
QListWidget::item:hover { background: $hover; }
QListWidget::item:selected { background: $selection; color: $selected; }

QGroupBox { border: 1px solid $border; border-radius: 12px; margin-top: 16px; padding: 12px 8px 8px 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 6px; color: $accent; font-weight: 700; }

QMenuBar { background: $window; color: $text; padding: 2px; }
QMenuBar::item { padding: 5px 10px; border-radius: 6px; background: transparent; }
QMenuBar::item:selected { background: $hover; }
QMenuBar::item:pressed { background: $accent; color: white; }
QMenu { background: $base; color: $text; border: 1px solid $border; border-radius: 10px; padding: 5px; }
QMenu::item { padding: 6px 22px 6px 12px; border-radius: 6px; background: transparent; }
QMenu::item:selected { background: $accent; color: white; }
QMenu::item:disabled { color: $muted; }
QMenu::icon, QMenu::indicator { left: 8px; }
QMenu::separator { height: 1px; background: $border; margin: 5px 8px; }
QMenu::indicator { width: 14px; height: 14px; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 4px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: $border; border-radius: 4px; min-width: 30px; }
QScrollBar::handle:hover { background: $accent; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {
    width: 0; height: 0; background: none; }
QToolTip { background: $base; color: $text; border: 1px solid $accent; border-radius: 6px; padding: 4px; }
QMessageBox QLabel { color: $text; }

QLabel#pin { font-size: 34pt; font-weight: 800; letter-spacing: 8px; }
QLabel#address { font-size: 12pt; font-weight: 700; color: $accent2; }
QTabBar { background: transparent; }
QTabBar::tab { background: $button; color: $muted; border: 1px solid $border; border-radius: 9px; padding: 6px 16px;
    margin-right: 6px; }
QTabBar::tab:selected { color: $text; border-color: $accent; font-weight: 700; }
QTabBar::tab:hover { background: $hover; }
QToolButton#swatch, QToolButton#glyph { padding: 0; border-radius: 9px; }
QToolButton#swatch:checked, QToolButton#glyph:checked { border: 2px solid $accent2; }
QPushButton:checked { border-color: $accent2; color: $accent2; }
""")


def resolve_theme(name, app=None):
    """The theme to use: dark or light as named, or for system the desktop's color scheme.
    Falls back to dark if Qt can't tell.
    """
    if name in THEMES:
        return name
    app = app or QApplication.instance()
    hints = app.styleHints() if app is not None else None
    if not hasattr(hints, "colorScheme"):
        return "dark"
    return "light" if hints.colorScheme() == Qt.ColorScheme.Light else "dark"


def apply_theme(app, name="dark", accent=DEFAULT_ACCENT):
    """Applies the theme and the accent color to the palette and the stylesheet of the whole app."""
    COLORS.clear()
    theme = resolve_theme(name, app)
    COLORS.update(THEMES[theme] | accent_colors(accent, theme))
    app.setStyle("Fusion")
    p = QPalette()
    roles = {
        QPalette.ColorRole.Window: COLORS["window"],
        QPalette.ColorRole.WindowText: COLORS["text"],
        QPalette.ColorRole.Base: COLORS["base"],
        QPalette.ColorRole.AlternateBase: COLORS["alt"],
        QPalette.ColorRole.Text: COLORS["text"],
        QPalette.ColorRole.Button: COLORS["button"],
        QPalette.ColorRole.ButtonText: COLORS["text"],
        QPalette.ColorRole.Highlight: COLORS["accent"],
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: COLORS["base"],
        QPalette.ColorRole.ToolTipText: COLORS["text"],
        QPalette.ColorRole.PlaceholderText: COLORS["muted"],
        QPalette.ColorRole.Link: COLORS["accent"],
        QPalette.ColorRole.Mid: COLORS["border"],
    }
    for role, value in roles.items():
        p.setColor(role, QColor(value))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor(COLORS["muted"]))
    app.setPalette(p)
    app.setStyleSheet(STYLE.substitute(COLORS, res=RESOURCES))
