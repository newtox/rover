import threading
from functools import partial

from PySide6 import QtCore, QtGui, QtWidgets

from .. import actions
from ..config import MAX_LABEL, DeckError
from ..i18n import tr
from .icons import KEY_ICONS, icon
from .style import COLORS

SWATCHES = ("", "#8b6cff", "#22c3ff", "#2fd08a", "#ffb547", "#ff7a45", "#ef4b5c", "#f06bc4", "#4b5bd6", "#5b6070")
VALUE = QtCore.Qt.ItemDataRole.UserRole
Q = QtCore.Qt.Key
KEY_NAMES = {
    Q.Key_Escape: "escape", Q.Key_Backspace: "backspace", Q.Key_Tab: "tab", Q.Key_Backtab: "tab", Q.Key_Return: "enter",
    Q.Key_Enter: "enter", Q.Key_Space: "space", Q.Key_CapsLock: "capslock", Q.Key_Print: "print", Q.Key_Pause: "pause",
    Q.Key_Home: "home", Q.Key_End: "end", Q.Key_Up: "up", Q.Key_Down: "down", Q.Key_Left: "left", Q.Key_Right: "right",
    Q.Key_PageUp: "pageup", Q.Key_PageDown: "pagedown", Q.Key_Insert: "insert", Q.Key_Delete: "delete",
    Q.Key_Menu: "menu", Q.Key_Plus: "plus", **{Q(Q.Key_F1.value + n): f"f{n + 1}" for n in range(24)},
}


def shortcut_name(key, modifiers):
    """The pressed keys as TuxDeck writes them, e.g. "ctrl+shift+m". None if only modifiers are down."""
    m = QtCore.Qt.KeyboardModifier
    names = [name for flag, name in ((m.ControlModifier, "ctrl"), (m.ShiftModifier, "shift"), (m.AltModifier, "alt"),
                                     (m.GroupSwitchModifier, "altgr"), (m.MetaModifier, "meta")) if modifiers & flag]
    name = KEY_NAMES.get(key)
    if name is None:
        if not 32 < key < 0x3000:
            return None
        name = chr(key).lower()
    elif modifiers & m.KeypadModifier and name in ("plus", "enter"):
        return None
    return "+".join([*names, name])


class ShortcutField(QtWidgets.QWidget):
    changed = QtCore.Signal()

    def __init__(self, value):
        super().__init__()
        box = QtWidgets.QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.edit = QtWidgets.QLineEdit(value)
        self.edit.setPlaceholderText("ctrl+shift+m")
        self.edit.textChanged.connect(self.changed)
        self.record = QtWidgets.QPushButton(tr("Press keys …"))
        self.record.setCheckable(True)
        self.record.setAutoDefault(False)
        self.record.toggled.connect(self._on_record)
        self.record.installEventFilter(self)
        box.addWidget(self.edit, 1)
        box.addWidget(self.record)

    def _on_record(self, on):
        self.record.setText(tr("Now press the shortcut") if on else tr("Press keys …"))
        if on:
            self.record.setFocus()
            self.record.grabKeyboard()
        else:
            self.record.releaseKeyboard()

    def eventFilter(self, _widget, event):
        """While recording, takes the next key combination instead of letting it do anything."""
        if not self.record.isChecked():
            return False
        if event.type() == QtCore.QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        if event.type() == QtCore.QEvent.Type.KeyPress:
            name = shortcut_name(event.key(), event.modifiers())
            if name:
                self.edit.setText(name)
                self.record.setChecked(False)
            return True
        if event.type() == QtCore.QEvent.Type.FocusOut:
            self.record.setChecked(False)
        return False

    def value(self):
        return self.edit.text()


class Chooser(QtWidgets.QWidget):
    """A list with search, for choosing a scene, a sound or a program. It's filled in the background,
    because the program may take a moment to answer.
    """

    picked = QtCore.Signal()
    loaded = QtCore.Signal(list)

    def __init__(self, load, value, title):
        super().__init__()
        self.current, self.title = value, title
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText(tr("Search …"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.list = QtWidgets.QListWidget()
        self.list.setFixedHeight(170)
        self.list.currentItemChanged.connect(self._on_current)
        self.hint = QtWidgets.QLabel(tr("Loading …"))
        self.hint.setObjectName("sub")
        for widget in (self.search, self.list, self.hint):
            box.addWidget(widget)
        self.loaded.connect(self._fill)
        threading.Thread(target=self._work, args=(load,), daemon=True).start()

    def _work(self, load):
        try:
            choices = load()
        except Exception:
            choices = []
        try:
            self.loaded.emit(choices)
        except RuntimeError:
            # The dialog was closed in the meantime.
            pass

    def _fill(self, choices):
        """Shows the choices. The saved one stays in the list, even if its program isn't running."""
        if self.current and not any(choice["value"] == self.current for choice in choices):
            choices = [{"value": self.current, "text": self.title or self.current}, *choices]
        self.list.blockSignals(True)
        for choice in choices:
            text = f"{choice['text']}   ·   {choice['group']}" if choice.get("group") else choice["text"]
            item = QtWidgets.QListWidgetItem(text)
            item.setData(VALUE, (choice["value"], choice["text"]))
            self.list.addItem(item)
            if choice["value"] == self.current:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self.hint.setVisible(not choices)
        self.hint.setText(tr("Nothing to choose. Is the program running?"))
        self.search.setVisible(len(choices) > 8)

    def _filter(self, text):
        wanted = text.casefold().strip()
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setHidden(wanted not in item.text().casefold())

    def _on_current(self, item, _previous):
        if item is not None:
            self.current, self.title = item.data(VALUE)
            self.picked.emit()

    def value(self):
        return self.current


class ButtonDialog(QtWidgets.QDialog):
    def __init__(self, parent, services, pages, button=None):
        """Creates or edits a button. After accept(), result_button is what to save."""
        super().__init__(parent)
        self.services, self.pages = services, pages
        self.button = button or {"label": "", "icon": "", "color": "", "action": {"type": ""}}
        self.result_button = None
        self.inputs = {}
        self.setWindowTitle(tr("Edit button") if button else tr("New button"))
        self.setMinimumWidth(570)
        box = QtWidgets.QVBoxLayout(self)
        box.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetFixedSize)
        box.setSpacing(12)
        self.form = QtWidgets.QFormLayout()
        self.form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setSpacing(10)
        box.addLayout(self.form)
        self.kind = QtWidgets.QComboBox()
        self.kind.setMaxVisibleItems(24)
        self._fill_kinds()
        self.form.addRow(tr("Action"), self.kind)
        self.fields = QtWidgets.QWidget()
        self.fields_form = QtWidgets.QFormLayout(self.fields)
        self.fields_form.setContentsMargins(0, 0, 0, 0)
        self.fields_form.setHorizontalSpacing(self.form.horizontalSpacing())
        self.form.addRow(self.fields)
        self.label = QtWidgets.QLineEdit(self.button["label"])
        self.label.setMaxLength(MAX_LABEL)
        self.label.setPlaceholderText(tr("Empty: chosen automatically"))
        self.form.addRow(tr("Label"), self.label)
        self.form.addRow(tr("Icon"), self._icon_picker())
        self.form.addRow(tr("Color"), self._color_picker())
        self.error = QtWidgets.QLabel()
        self.error.setObjectName("warn")
        self.error.setWordWrap(True)
        self.error.hide()
        box.addWidget(self.error)
        buttons = QtWidgets.QDialogButtonBox()
        save = buttons.addButton(tr("Save"), QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("primary")
        save.setDefault(True)
        buttons.addButton(tr("Cancel"), QtWidgets.QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        box.addWidget(buttons)
        self.kind.currentIndexChanged.connect(lambda _: self._show_fields({}))
        self._show_fields(self.button["action"])

    def _fill_kinds(self):
        """Lists all actions under the name of their program."""
        self.kind.addItem(tr("Choose …"), "")
        group = ""
        for entry in actions.catalog():
            if entry["group"] != group:
                group = entry["group"]
                self.kind.addItem(group.upper(), None)
                self.kind.model().item(self.kind.count() - 1).setEnabled(False)
            self.kind.addItem(icon(entry["icon"]), entry["label"], entry["type"])
        self.kind.setCurrentIndex(max(0, self.kind.findData(self.button["action"]["type"])))

    def _show_fields(self, action):
        """Shows what there is to fill in for the chosen action."""
        while self.fields_form.rowCount():
            self.fields_form.removeRow(0)
        self.inputs = {}
        kind = actions.ACTIONS.get(self.kind.currentData())
        for item in kind.fields if kind else ():
            value = str(action.get(item.name, item.default))
            if item.kind == "choice":
                load = partial(actions.choices, self.services, self.kind.currentData(), item.name)
                widget = Chooser(load, value, action.get("title", ""))
            elif item.kind == "page":
                pages = [{"value": page["id"], "text": page["name"]} for page in self.pages]
                widget = Chooser(lambda pages=pages: pages, value, action.get("title", ""))
            elif item.kind == "keys":
                widget = ShortcutField(value)
            else:
                widget = QtWidgets.QLineEdit(value)
            self.inputs[item.name] = widget
            label = QtWidgets.QLabel(item.label())
            label.setMinimumWidth(QtWidgets.QLabel(tr("Label")).sizeHint().width())
            self.fields_form.addRow(label, widget)
        self.fields.setVisible(bool(self.inputs))

    def _icon_picker(self):
        """The bundled icons, and a field for an emoji."""
        holder = QtWidgets.QWidget()
        box = QtWidgets.QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 0, 0)
        grid = QtWidgets.QGridLayout()
        grid.setSpacing(4)
        self.icons = {}
        for index, name in enumerate(KEY_ICONS):
            choice = QtWidgets.QToolButton()
            choice.setObjectName("glyph")
            choice.setIcon(icon(name))
            choice.setCheckable(True)
            choice.setChecked(name == self.button["icon"])
            choice.setFixedSize(32, 32)
            choice.setAccessibleName(name)
            choice.clicked.connect(lambda on, n=name: self._pick_icon(n if on else ""))
            self.icons[name] = choice
            grid.addWidget(choice, index // 12, index % 12)
        box.addLayout(grid)
        self.emoji = QtWidgets.QLineEdit("" if self.button["icon"] in KEY_ICONS else self.button["icon"])
        self.emoji.setPlaceholderText(tr("Or an emoji, e.g. {emoji}", emoji="🎉"))
        self.emoji.setMaxLength(12)
        self.emoji.textEdited.connect(lambda _: self._pick_icon("", keep=True))
        box.addWidget(self.emoji)
        return holder

    def _pick_icon(self, name, keep=False):
        for other, choice in self.icons.items():
            choice.setChecked(other == name)
        if not keep:
            self.emoji.clear()

    def _color_picker(self):
        """A few colors that work well as a button, and any other from Qt's color dialog."""
        holder = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(5)
        self.color = self.button["color"]
        self.swatches = {}
        for color in SWATCHES:
            swatch = QtWidgets.QToolButton()
            swatch.setObjectName("swatch")
            swatch.setCheckable(True)
            swatch.setFixedSize(30, 30)
            swatch.setAccessibleName(color or tr("No color"))
            px = QtGui.QPixmap(40, 40)
            px.fill(QtGui.QColor(color or COLORS["button"]))
            swatch.setIcon(QtGui.QIcon(px))
            swatch.setIconSize(QtCore.QSize(20, 20))
            swatch.clicked.connect(lambda _on, c=color: self._pick_color(c))
            self.swatches[color] = swatch
            row.addWidget(swatch)
        more = QtWidgets.QPushButton(tr("More …"))
        more.setAutoDefault(False)
        more.clicked.connect(self._more_colors)
        row.addWidget(more)
        row.addStretch(1)
        self._pick_color(self.color)
        return holder

    def _pick_color(self, color):
        self.color = color
        for other, swatch in self.swatches.items():
            swatch.setChecked(other == color)

    def _more_colors(self):
        color = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.color or COLORS["button"]), self)
        if color.isValid():
            self._pick_color(color.name())

    def _save(self):
        """Checks the input and closes, or says what's missing."""
        action = {"type": self.kind.currentData() or ""}
        kind = actions.ACTIONS.get(action["type"])
        for item in kind.fields if kind else ():
            widget = self.inputs[item.name]
            action[item.name] = widget.text() if isinstance(widget, QtWidgets.QLineEdit) else widget.value()
            if item.title and isinstance(widget, Chooser):
                action["title"] = widget.title
        try:
            if not action["type"]:
                raise DeckError(tr("Please choose an action."))
            action = actions.check(action)
        except DeckError as e:
            self.error.setText(str(e))
            self.error.show()
            return
        chosen = next((name for name, choice in self.icons.items() if choice.isChecked()), "")
        self.result_button = {**self.button, "label": self.label.text(), "icon": chosen or self.emoji.text().strip(),
                              "color": self.color, "action": action}
        self.accept()
