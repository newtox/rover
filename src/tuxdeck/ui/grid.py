from PySide6 import QtCore, QtGui, QtWidgets

from .icons import KEY_ICONS, draw
from .style import COLORS

MIME = "application/x-tuxdeck-slot"
MIN_KEY, MAX_KEY = 56, 150
GAP = 8
# In milliseconds, the same as on the devices.
REPEAT_AFTER, REPEAT_EVERY = 450, 140


def is_bright(color):
    """Whether dark text reads better on this color."""
    c = QtGui.QColor(color)
    return (c.red() * 299 + c.green() * 587 + c.blue() * 114) / 1000 > 145


class Key(QtWidgets.QWidget):
    """One place in the grid, drawn like on the devices. A click presses the button. While editing, it opens
    the editor instead, and the button can be dragged to another place.
    """

    pressed = QtCore.Signal(int)
    clicked = QtCore.Signal(int)
    menu = QtCore.Signal(int, QtCore.QPoint)
    dropped = QtCore.Signal(int, int)

    def __init__(self, slot):
        super().__init__()
        self.slot = slot
        self.button = None
        self.state = {}
        self.target = False
        self.origin = None
        self.editing = False
        self.down = False
        self.repeat = QtCore.QTimer(self)
        self.repeat.timeout.connect(self._press_again)
        self.setAcceptDrops(True)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_Hover)

    def show_button(self, button, state):
        """Shows the button with its state, or an empty place."""
        if (button, state) == (self.button, self.state):
            return
        self.button, self.state = button, state
        label = (button["label"] or button["auto_label"]) if button else ""
        self.setAccessibleName(label)
        self.setToolTip(label)
        self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        rim = 6 if self.down else 3
        rect = QtCore.QRectF(self.rect()).adjusted(rim, rim, -rim, -rim)
        hover = self.underMouse() or self.hasFocus()
        if not self.button:
            pen = QtGui.QPen(QtGui.QColor(COLORS["accent" if hover or self.target else "border"]), 1.5)
            pen.setStyle(QtCore.Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawRoundedRect(rect, 14, 14)
            draw(p, "plus", COLORS["accent" if hover else "muted"], self._centered(rect, 22))
            return
        if self.state.get("missing"):
            p.setOpacity(0.45)
        tone = self.button["color"] or COLORS["button"]
        text = COLORS["text"] if not self.button["color"] else "#15161d" if is_bright(tone) else "#ffffff"
        on = self.state.get("on")
        edge = "accent2" if on else "accent" if hover or self.target else "border"
        pen = QtGui.QPen(QtGui.QColor(COLORS[edge]), 3 if on or self.target else 1.2)
        if self.editing:
            pen.setStyle(QtCore.Qt.PenStyle.DashLine)
            pen.setColor(QtGui.QColor(COLORS["accent"]))
        p.setPen(pen)
        p.setBrush(QtGui.QColor(tone))
        p.drawRoundedRect(rect, 14, 14)
        inner = rect.adjusted(6, 6, -6, -6)
        note = self.state.get("text") or ""
        size = max(8.0, min(inner.height() * 0.13, 13.0))
        font = QtGui.QFont(self.font())
        font.setPointSizeF(size)
        font.setWeight(QtGui.QFont.Weight.DemiBold)
        p.setFont(font)
        line = QtGui.QFontMetricsF(font).height()
        bottom = line * (2 if note else 1) + 2
        above = inner.adjusted(0, 0, 0, -bottom)
        glyph = self._centered(above, min(above.height() - 4, inner.width() * 0.5, 64))
        name = self.button["icon"] or self.button["auto_icon"]
        if name in KEY_ICONS:
            draw(p, name, text, glyph)
        else:
            emoji = QtGui.QFont(self.font())
            emoji.setPixelSize(max(10, round(glyph.height() * 0.85)))
            p.setFont(emoji)
            p.setPen(QtGui.QColor(text))
            p.drawText(above, QtCore.Qt.AlignmentFlag.AlignCenter, name)
            p.setFont(font)
        p.setPen(QtGui.QColor(text))
        lines = [self.button["label"] or self.button["auto_label"], *([note] if note else [])]
        for index, content in enumerate(lines):
            place = QtCore.QRectF(inner.left(), inner.bottom() - bottom + index * line, inner.width(), line)
            p.drawText(place, QtCore.Qt.AlignmentFlag.AlignCenter,
                       p.fontMetrics().elidedText(content, QtCore.Qt.TextElideMode.ElideRight, int(place.width())))

    @staticmethod
    def _centered(rect, size):
        size = max(size, 12)
        return QtCore.QRectF(rect.center().x() - size / 2, rect.center().y() - size / 2, size, size)

    def set_editing(self, on):
        self.repeat.stop()
        self.editing = on
        self.update()

    def _opens_editor(self):
        return self.editing or not self.button

    def _press_again(self):
        self.repeat.setInterval(REPEAT_EVERY)
        self.pressed.emit(self.slot)

    def keyPressEvent(self, event):
        if event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter, QtCore.Qt.Key.Key_Space):
            (self.clicked if self._opens_editor() else self.pressed).emit(self.slot)
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event):
        self.repeat.stop()
        self.menu.emit(self.slot, event.globalPos())

    def mousePressEvent(self, event):
        """Presses the button. One like volume repeats while it's held."""
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return
        if self._opens_editor():
            self.origin = event.position().toPoint()
            return
        self.down = True
        self.update()
        if self.button.get("repeat"):
            self.repeat.start(REPEAT_AFTER)
        self.pressed.emit(self.slot)

    def mouseReleaseEvent(self, event):
        if event.button() != QtCore.Qt.MouseButton.LeftButton:
            return
        self.repeat.stop()
        self.down = False
        self.update()
        if self.origin is not None:
            self.origin = None
            if self.rect().contains(event.position().toPoint()):
                self.clicked.emit(self.slot)

    def hideEvent(self, event):
        self.repeat.stop()
        self.down = False
        super().hideEvent(event)

    def mouseMoveEvent(self, event):
        """Starts dragging the button to another place."""
        if self.origin is None or not self.button:
            return
        distance = (event.position().toPoint() - self.origin).manhattanLength()
        if distance < QtWidgets.QApplication.startDragDistance():
            return
        self.origin = None
        data = QtCore.QMimeData()
        data.setData(MIME, str(self.slot).encode())
        drag = QtGui.QDrag(self)
        drag.setMimeData(data)
        drag.setPixmap(self.grab())
        drag.setHotSpot(self.rect().center())
        drag.exec(QtCore.Qt.DropAction.MoveAction)

    def _set_target(self, on):
        self.target = on
        self.update()

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()
            self._set_target(True)

    def dragLeaveEvent(self, _):
        self._set_target(False)

    def dropEvent(self, event):
        self._set_target(False)
        source = int(bytes(event.mimeData().data(MIME)))
        event.acceptProposedAction()
        if source != self.slot:
            self.dropped.emit(source, self.slot)


class Grid(QtWidgets.QWidget):
    """The places of a page. They stay square and only grow up to MAX_KEY, however big the window is."""

    pressed = QtCore.Signal(int)
    clicked = QtCore.Signal(int)
    menu = QtCore.Signal(int, QtCore.QPoint)
    dropped = QtCore.Signal(int, int)

    def __init__(self):
        super().__init__()
        self.keys = []
        self.shape = None
        self.editing = False

    def size_for(self, key):
        """How big the grid is with places of this size."""
        rows, columns = self.shape or (1, 1)
        return QtCore.QSize(columns * (key + GAP) - GAP, rows * (key + GAP) - GAP)

    def set_editing(self, on):
        self.editing = on
        for key in self.keys:
            key.set_editing(on)

    def show_page(self, page, shape, states):
        """Shows a page. The places are only rebuilt when the grid's size changes."""
        if tuple(shape) != self.shape:
            self.shape = tuple(shape)
            for key in self.keys:
                key.hide()
                key.deleteLater()
            rows, columns = shape
            self.keys = [Key(slot) for slot in range(rows * columns)]
            for key in self.keys:
                key.setParent(self)
                key.set_editing(self.editing)
                key.pressed.connect(self.pressed)
                key.clicked.connect(self.clicked)
                key.menu.connect(self.menu)
                key.dropped.connect(self.dropped)
                key.show()
            self.setMinimumSize(self.size_for(MIN_KEY))
            self._arrange()
        for key, button in zip(self.keys, page["buttons"], strict=False):
            key.show_button(button, states.get(button["id"], {}) if button else {})

    def _arrange(self):
        """Puts the places in the middle, as big as they fit."""
        if not self.shape:
            return
        rows, columns = self.shape
        side = min((self.width() + GAP) // columns, (self.height() + GAP) // rows) - GAP
        side = max(MIN_KEY, min(MAX_KEY, side))
        used = self.size_for(side)
        left, top = (self.width() - used.width()) // 2, (self.height() - used.height()) // 2
        for key in self.keys:
            row, column = divmod(key.slot, columns)
            key.setGeometry(left + column * (side + GAP), top + row * (side + GAP), side, side)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()
