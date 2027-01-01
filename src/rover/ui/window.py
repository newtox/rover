import os
import threading

from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__, desktop_entry
from ..accents import accent_icon, accent_names
from ..config import SHAPES, DeckError, new_id, save_config
from ..constants import APP_NAME, RESOURCES
from ..i18n import available_languages, tr
from ..server import local_address
from .button_dialog import ButtonDialog
from .devices import DevicesDialog, PairDialog
from .grid import MAX_KEY, Grid
from .grid_dialog import GridDialog
from .icons import icon
from .locate import install_path, reveal, show_location_label
from .style import apply_theme
from .update import Updater

ICON_PATH = RESOURCES / "icon.png"
REPO_URL = "https://github.com/newtox/rover"


class Bridge(QtCore.QObject):
    """Brings changes from the server's threads to the window."""

    deck_changed = QtCore.Signal()
    states_changed = QtCore.Signal()
    streams_changed = QtCore.Signal()
    pressed = QtCore.Signal(str, str)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, cfg, deck, hub, server, pairing, services, server_error=""):
        super().__init__()
        self.cfg, self.deck, self.hub, self.server = cfg, deck, hub, server
        self.pairing, self.services, self.server_error = pairing, services, server_error
        self.tray = None
        self.watching = False
        self.running = set()
        self.restart_requested = False
        self.update_path = None
        self.filling = False
        self.page_id = deck.pages()[0]["id"]
        self.updater = Updater(self)
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QtGui.QIcon(str(ICON_PATH)))
        self.resize(*(cfg["window"] or (820, 600)))
        self.menu_icons = []
        self._build()
        self._build_menu()
        self.bridge = Bridge()
        self.bridge.deck_changed.connect(self.refresh)
        self.bridge.states_changed.connect(self.refresh_grid)
        self.bridge.streams_changed.connect(self.refresh_status)
        self.bridge.pressed.connect(self._on_pressed)
        deck.listeners.append(self.bridge.deck_changed.emit)
        hub.listeners.append(self.bridge.states_changed.emit)
        server.on_streams = self.bridge.streams_changed.emit
        hints = QtWidgets.QApplication.instance().styleHints()
        if hasattr(hints, "colorSchemeChanged"):
            hints.colorSchemeChanged.connect(self.on_color_scheme)
        self.apply_icons()
        self.refresh()
        if cfg["update_check"]:
            QtCore.QTimer.singleShot(8000, lambda: self.updater.check_now(manual=False))

    # The update dialog reports its progress through this.
    @property
    def status_note(self):
        return self.note.text()

    @status_note.setter
    def status_note(self, text):
        self.note.setText(text)

    def _build(self):
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        box = QtWidgets.QVBoxLayout(central)
        box.setContentsMargins(14, 8, 14, 6)
        box.setSpacing(12)
        top = QtWidgets.QHBoxLayout()
        self.tabs = QtWidgets.QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.currentChanged.connect(self._on_tab)
        self.tabs.tabBarDoubleClicked.connect(lambda index: index >= 0 and self.rename_page())
        self.tabs.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.customContextMenuRequested.connect(self._page_menu)
        self.add_button = QtWidgets.QToolButton()
        self.add_button.setToolTip(tr("New page or grid"))
        self.add_button.setAccessibleName(tr("New page or grid"))
        self.add_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        add_menu = QtWidgets.QMenu(self.add_button)
        self._mark(add_menu.addAction(tr("New page"), self.add_page), "page")
        self._mark(add_menu.addAction(tr("Own grid …"), self.choose_grid), "plus")
        self.add_button.setMenu(add_menu)
        self.edit_toggle = QtWidgets.QPushButton(tr("Edit"))
        self.edit_toggle.setCheckable(True)
        self.edit_toggle.toggled.connect(self.set_editing)
        self.size_box = QtWidgets.QComboBox()
        self.size_box.setToolTip(tr("Buttons per page"))
        self.size_box.activated.connect(self._on_size)
        self.connect_button = QtWidgets.QPushButton(tr("Connect device"))
        self.connect_button.setObjectName("primary")
        self.connect_button.clicked.connect(self.connect_device)
        top.addWidget(self.tabs, 1)
        for widget in (self.edit_toggle, self.add_button, self.size_box, self.connect_button):
            top.addWidget(widget)
        box.addLayout(top)
        self.grid = Grid()
        self.grid.pressed.connect(self.press_slot)
        self.grid.clicked.connect(self.edit_button)
        self.grid.menu.connect(self._button_menu)
        self.grid.dropped.connect(lambda a, b: self._try(lambda: self.deck.swap(self.page_id, a, b)))
        box.addWidget(self.grid, 1)
        self.note = QtWidgets.QLabel()
        self.note.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        self.status = QtWidgets.QLabel()
        self.status.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.statusBar().addWidget(self.note, 1)
        self.statusBar().addPermanentWidget(self.status)
        self.set_editing(False)

    def _build_menu(self):
        bar = self.menuBar()
        file_menu = bar.addMenu(tr("&File"))
        self._mark(file_menu.addAction(tr("Open the deck in the browser"), self.open_in_browser), "link")
        file_menu.addSeparator()
        self._mark(file_menu.addAction(tr("Quit"), self.quit_app), "quit").setShortcut(QtGui.QKeySequence("Ctrl+Q"))

        devices = bar.addMenu(tr("&Devices"))
        self._mark(devices.addAction(tr("Connect device"), self.connect_device), "connect")
        self._mark(devices.addAction(tr("Devices …"), self.show_devices), "phone")

        settings = bar.addMenu(tr("&Settings"))
        self._mark(settings.addAction(tr("Change port …"), self.change_port), "route")
        settings.addSeparator()
        themes = (("dark", tr("Dark")), ("light", tr("Light")), ("system", tr("System")))
        self._choices(settings, tr("Theme"), "theme", themes,
                      self.cfg["theme"], self.set_theme)
        self._choices(settings, tr("Accent color"), "palette", accent_names(), self.cfg["accent"], self.set_accent,
                      accent_icon)
        self._choices(settings, tr("Language"), "link", available_languages().items(), self.cfg["language"],
                      self.set_language)
        settings.addSeparator()
        autostart = settings.addAction(tr("Start at login"))
        autostart.setCheckable(True)
        autostart.setChecked(desktop_entry.autostart_enabled())
        autostart.toggled.connect(self.set_autostart)
        self.autostart_action = autostart
        tray = settings.addAction(tr("Minimize to tray on close"))
        tray.setCheckable(True)
        tray.setChecked(self.cfg["close_to_tray"])
        tray.setEnabled(QtWidgets.QSystemTrayIcon.isSystemTrayAvailable())
        tray.toggled.connect(lambda on: self._set("close_to_tray", on))
        settings.addSeparator()
        if os.environ.get("APPIMAGE"):
            self._mark(settings.addAction(tr("Add to application menu"), self.add_to_app_menu), "menu_add")
            self._mark(settings.addAction(tr("Remove from application menu"), self.remove_from_app_menu),
                       "menu_remove")
            settings.addSeparator()
        auto = settings.addAction(tr("Check for updates at start"))
        auto.setCheckable(True)
        auto.setChecked(self.cfg["update_check"])
        auto.toggled.connect(lambda on: self._set("update_check", on))

        help_menu = bar.addMenu(tr("&Help"))
        self._mark(help_menu.addAction(tr("Project on GitHub"),
                                       lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl(REPO_URL))), "github")
        self._mark(help_menu.addAction(show_location_label(), self.show_location), "folder")
        help_menu.addSeparator()
        self._mark(help_menu.addAction(tr("Check for updates …"), lambda: self.updater.check_now(manual=True)),
                   "update")
        help_menu.addSeparator()
        self._mark(help_menu.addAction(tr("About {app}", app=APP_NAME), self.show_about), "info")

    def _choices(self, menu, title, glyph, options, current, action, picture=None):
        """Adds a submenu where one of the options is checked."""
        sub = menu.addMenu(title)
        self._mark(sub.menuAction(), glyph)
        group = QtGui.QActionGroup(self)
        for value, label in options:
            entry = sub.addAction(label)
            if picture:
                entry.setIcon(picture(value))
            entry.setCheckable(True)
            entry.setChecked(value == current)
            entry.triggered.connect(lambda _=False, v=value: action(v))
            group.addAction(entry)

    def _mark(self, action, name):
        """Remembers which icon the menu action gets, so it can be redrawn when the theme changes."""
        self.menu_icons.append((action, name))
        return action

    def apply_icons(self):
        """Redraws all icons in the current theme's colors."""
        for action, name in self.menu_icons:
            action.setIcon(icon(name))
        self.add_button.setIcon(icon("plus"))
        self.connect_button.setIcon(icon("connect", "#ffffff"))

    def _set(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)

    def _note(self, text):
        self.note.setText(text)

    def _try(self, change):
        """Changes the deck and shows why, if it doesn't work."""
        try:
            return change()
        except DeckError as e:
            QtWidgets.QMessageBox.warning(self, APP_NAME, str(e))
            return None

    def _ask(self, title, label, value, limits=None):
        """Asks for a text, or for a number if there are limits. Returns None if it was canceled."""
        dialog = QtWidgets.QInputDialog(self)
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setOkButtonText(tr("OK"))
        dialog.setCancelButtonText(tr("Cancel"))
        if limits:
            dialog.setInputMode(QtWidgets.QInputDialog.InputMode.IntInput)
            dialog.setIntRange(*limits)
            dialog.setIntValue(value)
        else:
            dialog.setTextValue(value)
        dialog.setFixedSize(dialog.sizeHint().expandedTo(QtCore.QSize(340, 0)))
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return None
        return dialog.intValue() if limits else dialog.textValue()

    # Pages

    def page(self):
        """The page that is shown. The first one if it was deleted, e.g. on a phone."""
        pages = self.deck.pages()
        page = next((page for page in pages if page["id"] == self.page_id), pages[0])
        self.page_id = page["id"]
        return page

    def refresh(self):
        """Shows the deck after a change."""
        current = self.page()
        self.filling = True
        pages = self.deck.pages()
        while self.tabs.count() > len(pages):
            self.tabs.removeTab(self.tabs.count() - 1)
        while self.tabs.count() < len(pages):
            self.tabs.addTab("")
        for index, page in enumerate(pages):
            self.tabs.setTabText(index, page["name"].replace("&", "&&"))
            self.tabs.setTabData(index, page["id"])
            if page["id"] == current["id"]:
                self.tabs.setCurrentIndex(index)
        self._fill_sizes()
        self.filling = False
        self.refresh_grid()
        self._limit_size()
        self.refresh_status()

    def _fill_sizes(self):
        """Lists the usual grids, and the user's own one if it's in use."""
        current = tuple(self.cfg["shape"])
        self.size_box.clear()
        for rows, columns in sorted({*SHAPES, current}):
            self.size_box.addItem(f"{rows} × {columns}", [rows, columns])
        self.size_box.addItem(tr("Own grid …"), None)
        self.size_box.setCurrentIndex(self.size_box.findText(f"{current[0]} × {current[1]}"))

    def _limit_size(self):
        """Lets the window grow only as far as the buttons do."""
        margins = self.centralWidget().layout().contentsMargins()
        biggest = self.grid.size_for(MAX_KEY)
        width = biggest.width() + margins.left() + margins.right()
        height = biggest.height() + self.sizeHint().height() - self.grid.minimumHeight()
        self.setMaximumSize(QtCore.QSize(width, height).expandedTo(self.minimumSizeHint()))

    def refresh_grid(self):
        page = self.page()
        page["buttons"] = [button and {**button, **self.server.look(button)} for button in page["buttons"]]
        self.grid.show_page(page, self.cfg["shape"], self.hub.states)

    def address(self):
        return f"http://{local_address()}:{self.server.port}"

    def refresh_status(self):
        """Shows the address and how many devices have the deck open."""
        if not self.server.port:
            self.status.setText(tr("The server isn't running: {error}", error=self.server_error))
            return
        count = len(self.server.connected())
        devices = tr("1 device connected") if count == 1 else tr("{n} devices connected", n=count)
        self.status.setText(f"{self.address()}  ·  {devices}")

    def _on_tab(self, index):
        if not self.filling and index >= 0:
            self.page_id = self.tabs.tabData(index)
            self.refresh_grid()

    def _on_size(self, index):
        shape = self.size_box.itemData(index)
        if shape:
            self._try(lambda: self.deck.set_shape(*shape))
        else:
            self.choose_grid()

    def choose_grid(self):
        """Asks for the rows and columns of a grid that isn't in the list."""
        dialog = GridDialog(self, self.cfg["shape"])
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._try(lambda: self.deck.set_shape(*dialog.shape()))
        else:
            self._fill_sizes()

    def _page_menu(self, pos):
        index = self.tabs.tabAt(pos)
        if index < 0:
            return
        self.tabs.setCurrentIndex(index)
        menu = QtWidgets.QMenu(self)
        menu.addAction(icon("edit"), tr("Rename page"), self.rename_page)
        left = menu.addAction(icon("back"), tr("Move left"), lambda: self.deck.move_page(self.page_id, -1))
        left.setEnabled(index > 0)
        right = menu.addAction(tr("Move right"), lambda: self.deck.move_page(self.page_id, 1))
        right.setEnabled(index < self.tabs.count() - 1)
        menu.addSeparator()
        delete = menu.addAction(icon("trash"), tr("Delete page"), self.delete_page)
        delete.setEnabled(self.tabs.count() > 1)
        menu.exec(self.tabs.mapToGlobal(pos))

    def add_page(self):
        name = self._ask(tr("New page"), tr("Name of the page"), "")
        if name and name.strip():
            page_id = self._try(lambda: self.deck.add_page(name))
            if page_id:
                self.page_id = page_id
                self.refresh()

    def rename_page(self):
        name = self._ask(tr("Rename page"), tr("Name of the page"), self.page()["name"])
        if name is not None:
            self._try(lambda: self.deck.rename_page(self.page_id, name))

    def delete_page(self):
        answer = QtWidgets.QMessageBox.question(self, tr("Delete page"), tr("Delete this page with all its buttons?"))
        if answer == QtWidgets.QMessageBox.StandardButton.Yes:
            self._try(lambda: self.deck.delete_page(self.page_id))

    # Buttons

    def set_editing(self, on):
        """Switches between pressing the buttons and changing them."""
        self.edit_toggle.setText(tr("Done") if on else tr("Edit"))
        self.grid.set_editing(on)
        self.note.setText(tr("Click a button to edit it, or drag it to move it.") if on else
                          tr("Click a button to press it, right-click to edit it."))

    def edit_button(self, slot):
        """Opens the editor for a place, with its button if it has one."""
        page_id, button = self.page_id, self.page()["buttons"][slot]
        dialog = ButtonDialog(self, self.services, self.deck.pages(), button)
        if dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self._try(lambda: self.deck.set_button(page_id, slot, dialog.result_button))

    def _button_menu(self, slot, pos):
        buttons = self.page()["buttons"]
        button = buttons[slot]
        menu = QtWidgets.QMenu(self)
        if button:
            menu.addAction(icon("edit"), tr("Edit"), lambda: self.edit_button(slot))
            free = next((i for i in range(len(self.grid.keys)) if buttons[i] is None), None)
            copy = menu.addAction(icon("copy"), tr("Duplicate"), lambda: self._try(
                lambda: self.deck.set_button(self.page_id, free, {**button, "id": new_id()})))
            copy.setEnabled(free is not None)
            menu.addSeparator()
            menu.addAction(icon("trash"), tr("Delete"),
                           lambda: self._try(lambda: self.deck.set_button(self.page_id, slot, None)))
        else:
            menu.addAction(icon("plus"), tr("New button"), lambda: self.edit_button(slot))
        menu.exec(pos)

    def press_slot(self, slot):
        """Presses the button in this place. One that goes to a page does that right here."""
        button = self.page()["buttons"][slot]
        if button and button["action"]["type"] == "page":
            self.page_id = button["action"]["page"]
            self.refresh()
        elif button:
            self.press(button["id"])

    def press(self, button_id):
        """Presses a button in the background, because the program may take a moment. While it does,
        pressing the same button again is ignored.
        """
        if button_id in self.running:
            return
        self.running.add(button_id)

        def work():
            error = ""
            try:
                self.hub.press(button_id)
            except DeckError as e:
                error = str(e)
            finally:
                self.bridge.pressed.emit(button_id, error)

        threading.Thread(target=work, daemon=True).start()

    def _on_pressed(self, button_id, error):
        self.running.discard(button_id)
        self._note(error)

    # Devices

    def connect_device(self):
        if not self.server.port:
            self.change_port()
            return
        if PairDialog(self, self.pairing, self.address()).exec() == QtWidgets.QDialog.DialogCode.Accepted:
            self.note.setText(tr("“{name}” is connected.", name=self.cfg["devices"][-1]["name"]))

    def show_devices(self):
        DevicesDialog(self, self.pairing, self.server).exec()

    def open_in_browser(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(f"http://localhost:{self.server.port}"))

    def change_port(self):
        """Moves the server to another port, e.g. because another program uses it."""
        text = tr("Port, from 1024 to 65535. Connected devices have to open the new address.")
        if self.server_error:
            text = tr("The server isn't running: {error}", error=self.server_error) + "\n\n" + text
        port = self._ask(tr("Change port"), text, self.cfg["port"], (1024, 65535))
        if port is None or (port == self.cfg["port"] and self.server.port):
            return
        was_running = bool(self.server.port)
        self.server.stop()
        self.server_error = ""
        try:
            self.server.start(port)
        except OSError as e:
            error = e.strerror or str(e)
            try:
                if was_running:
                    self.server.start(self.cfg["port"])
                else:
                    self.server_error = error
            except OSError:
                self.server_error = error
            QtWidgets.QMessageBox.warning(self, APP_NAME, tr("Port {port} can't be used: {error}", port=port,
                                                             error=error))
        else:
            self._set("port", port)
        self.refresh_status()

    # Window

    def set_theme(self, name):
        self._set("theme", name)
        self.restyle()

    def set_accent(self, name):
        self._set("accent", name)
        self.restyle()

    def on_color_scheme(self, _scheme):
        """Follows the system's light or dark mode when the theme is set to system."""
        if self.cfg["theme"] == "system":
            self.restyle()

    def restyle(self):
        """Applies the theme and the accent color, also on the connected devices."""
        apply_theme(QtWidgets.QApplication.instance(), self.cfg["theme"], self.cfg["accent"])
        self.server.publish("deck")
        self.apply_icons()
        if self.tray is not None:
            self.tray.apply_icons()
        for key in self.grid.keys:
            key.update()

    def set_language(self, code):
        """Saves the language and offers to restart, because it only applies at startup."""
        if code == self.cfg["language"]:
            return
        self._set("language", code)
        answer = QtWidgets.QMessageBox.question(
            self, APP_NAME, tr("The language will change after a restart. Restart now?"))
        if answer == QtWidgets.QMessageBox.StandardButton.Yes:
            self.restart_requested = True
            QtWidgets.QApplication.quit()

    def set_autostart(self, on):
        """Adds or removes Rover from the desktop's autostart."""
        try:
            if on:
                desktop_entry.enable_autostart()
            else:
                desktop_entry.disable_autostart()
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, APP_NAME, tr("Could not change the autostart: {error}", error=e))
        self.autostart_action.blockSignals(True)
        self.autostart_action.setChecked(desktop_entry.autostart_enabled())
        self.autostart_action.blockSignals(False)

    def add_to_app_menu(self):
        try:
            desktop_entry.install(os.environ["APPIMAGE"], ICON_PATH)
        except (OSError, KeyError) as e:
            QtWidgets.QMessageBox.warning(self, APP_NAME, tr("Could not create the menu entry: {error}", error=e))
            return
        QtWidgets.QMessageBox.information(
            self, APP_NAME,
            tr("{app} is now in your application menu. If you move the AppImage, add it again.", app=APP_NAME))

    def remove_from_app_menu(self):
        desktop_entry.remove()
        self.note.setText(tr("Menu entry removed."))

    def offer_app_menu(self):
        """Asks once whether to add the AppImage to the application menu, if it isn't there yet."""
        appimage = os.environ.get("APPIMAGE")
        if not appimage or self.cfg["menu_entry_asked"] or desktop_entry.is_installed(appimage):
            return
        self._set("menu_entry_asked", True)
        answer = QtWidgets.QMessageBox.question(self, APP_NAME, tr("Add {app} to your application menu?", app=APP_NAME))
        if answer == QtWidgets.QMessageBox.StandardButton.Yes:
            self.add_to_app_menu()

    def show_location(self):
        """Shows the AppImage or install folder in the file manager, or its path if that doesn't work."""
        path = install_path()
        if not reveal(path):
            QtWidgets.QMessageBox.information(self, APP_NAME, str(path))

    def show_about(self):
        QtWidgets.QMessageBox.about(
            self, tr("About {app}", app=APP_NAME),
            f"<h3>{APP_NAME} {__version__}</h3>"
            f"<p>{tr('Turns your phone into a stream deck for your Linux PC.')}</p>"
            f'<p><a href="{REPO_URL}">{REPO_URL}</a></p>'
            f"<p>{tr('Unofficial project, not affiliated with Elgato.')}</p>")

    def show_window(self):
        """Brings the window to the front, also from the tray."""
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()
        self.updater.show_pending()

    def _watch(self, on):
        """Only keeps the buttons' states up to date while the window can be seen."""
        if on != self.watching:
            self.watching = on
            self.hub.watch(on)

    def showEvent(self, event):
        super().showEvent(event)
        self._watch(True)

    def hideEvent(self, event):
        super().hideEvent(event)
        self._watch(False)

    def closeEvent(self, event):
        """Closing hides the window in the tray if that's turned on, otherwise it quits."""
        if not (self.isMaximized() or self.isFullScreen()):
            self._set("window", [self.width(), self.height()])
        if self.tray is not None and self.cfg["close_to_tray"]:
            event.ignore()
            self.hide()
            return
        event.accept()
        QtWidgets.QApplication.quit()

    def quit_app(self):
        QtWidgets.QApplication.quit()
