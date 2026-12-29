import json

from PySide6 import QtCore, QtGui, QtSvg, QtWidgets

from ..constants import RESOURCES
from .style import COLORS

# The icons for buttons, shared with the page on the devices.
KEY_ICONS = json.loads((RESOURCES / "icons.json").read_text("utf-8"))
PATHS = {
    **KEY_ICONS,
    "github": '<path d="M9 19c-4.3 1.4-4.3-2.5-6-3m12 5v-3.5c0-1 .1-1.4-.5-2 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2'
              ' 4.2 4.2 0 0 0-.1-3.2s-1.1-.3-3.5 1.3a12.3 12.3 0 0 0-6.2 0C6.5 2.8 5.4 3.1 5.4 3.1a4.2 4.2 0 0 0-.1 3.2'
              ' 4.6 4.6 0 0 0-1.3 3.2c0 4.6 2.7 5.7 5.5 6-.6.6-.6 1.2-.5 2V21"/>',
    "menu_add": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5"'
                ' rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/>'
                '<path d="M16.75 13.5v6.5M13.5 16.75H20"/>',
    "menu_remove": '<rect x="4" y="4" width="6.5" height="6.5" rx="1.5"/><rect x="13.5" y="4" width="6.5" height="6.5"'
                   ' rx="1.5"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.5"/><path d="M13.5 16.75H20"/>',
    "quit": '<path d="M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4"/><path d="M15 16.5 19.5 12 15 7.5M19.5 12H9"/>',
    "palette": '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.5 0 2-1 1.5-2.2'
               '-.6-1.5.3-2.8 2-2.8h1.7a3.3 3.3 0 0 0 3.3-3.3C20.5 7.3 16.7 3.5 12 3.5z"/>'
               '<circle cx="8" cy="11" r="1"/><circle cx="11.5" cy="7.5" r="1"/><circle cx="15.5" cy="9" r="1"/>',
    "theme": '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/>',
    "update": '<path d="M7 17.5a4.5 4.5 0 0 1-.5-9 6 6 0 0 1 11.3 1.6 3.8 3.8 0 0 1-.3 7.4"/>'
              '<path d="M12 11.5v8M9 16.5l3 3 3-3"/>',
    "window": '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="M3.5 9h17"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5v.01"/>',
    "phone": '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M11 18.5h2"/>',
    "connect": '<rect x="3" y="2.5" width="10" height="19" rx="2.5"/><path d="M7 18.5h2M19 8v8M15 12h8"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "edit": '<path d="M4 20l1-4.5L16.5 4 20 7.5 8.5 19z"/>',
    "trash": '<path d="M4.5 7h15M9 7V4.5h6V7M6.5 7l1 13h9l1-13"/>',
    "copy": '<rect x="8" y="8" width="12" height="12" rx="2"/>'
            '<path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/>',
}

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="2"'
       ' stroke-linecap="round" stroke-linejoin="round">{body}</svg>')


def draw(painter, name, color, rect):
    """Draws one of the line icons into the rectangle."""
    data = SVG.format(color=color, body=PATHS[name].replace("currentColor", color)).encode()
    QtSvg.QSvgRenderer(QtCore.QByteArray(data)).render(painter, rect)


def ratio():
    """The pixel ratio to render icons at, at least 2, so they stay sharp on scaled screens."""
    app = QtWidgets.QApplication.instance()
    screen = app.primaryScreen() if app is not None else None
    return max(2.0, screen.devicePixelRatio() if screen is not None else 1.0)


def pixmap(name, color=None, size=18):
    """Renders one of the line icons in the given color and size."""
    scale = ratio()
    px = QtGui.QPixmap(round(size * scale), round(size * scale))
    px.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(px)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    draw(painter, name, color or COLORS["text"], QtCore.QRectF(0, 0, size * scale, size * scale))
    painter.end()
    px.setDevicePixelRatio(scale)
    return px


def icon(name, color=None, size=18):
    """A QIcon with a normal and a disabled look."""
    result = QtGui.QIcon()
    result.addPixmap(pixmap(name, color, size), QtGui.QIcon.Mode.Normal)
    result.addPixmap(pixmap(name, COLORS["muted"], size), QtGui.QIcon.Mode.Disabled)
    return result
