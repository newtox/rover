import socket
import time

import pytest
from PySide6 import QtCore, QtTest, QtWidgets

from tuxdeck.hub import Hub
from tuxdeck.pairing import Pairing
from tuxdeck.server import DeckServer
from tuxdeck.ui import window as window_module
from tuxdeck.ui.button_dialog import ButtonDialog
from tuxdeck.ui.grid_dialog import GridDialog
from tuxdeck.ui.style import apply_theme
from tuxdeck.ui.window import MainWindow


def wait_for(check):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        QtWidgets.QApplication.processEvents()
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("nothing happened")


@pytest.fixture
def window(deck, services, programs):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    deck.cfg["update_check"] = False
    apply_theme(app, "dark")
    hub = Hub(deck, services)
    pairing = Pairing(deck)
    server = DeckServer(deck, hub, pairing, services)
    server.start(0, "127.0.0.1")
    hub.start()
    window = MainWindow(deck.cfg, deck, hub, server, pairing, services)
    window.show()
    yield window
    window.hide()
    server.stop()
    hub.stop()


def buttons(window):
    return window.deck.pages()[0]["buttons"]


def choose(dialog, action):
    dialog.kind.setCurrentIndex(dialog.kind.findData(action))


def test_new_button_from_the_editor(window, monkeypatch):
    def fill(dialog):
        choose(dialog, "tuxpad.play")
        chooser = dialog.inputs["sound"]
        wait_for(lambda: chooser.list.count() == 2)
        chooser.list.setCurrentRow(0)
        dialog.label.setText("Horn")
        dialog.icons["star"].click()
        dialog._save()
        return dialog.result()

    monkeypatch.setattr(ButtonDialog, "exec", fill)
    slot = buttons(window).index(None)
    window.grid.keys[slot].clicked.emit(slot)
    button = buttons(window)[slot]
    assert button["action"] == {"type": "tuxpad.play", "sound": "8", "title": "Airhorn"}
    assert (button["label"], button["icon"]) == ("Horn", "star")


def test_editor_keeps_a_choice_whose_program_is_closed(window, programs, services):
    programs["tuxpad"].close()
    button = {"id": "x", "label": "", "icon": "🎉", "color": "#8b6cff",
              "action": {"type": "tuxpad.play", "sound": "8", "title": "Airhorn"}}
    dialog = ButtonDialog(window, services, window.deck.pages(), button)
    wait_for(lambda: dialog.inputs["sound"].list.count() == 1)
    dialog._save()
    assert dialog.result_button == button


def test_editor_says_what_is_missing(window, services):
    dialog = ButtonDialog(window, services, window.deck.pages())
    dialog._save()
    assert dialog.result_button is None and dialog.error.text()
    choose(dialog, "keys")
    dialog._save()
    assert dialog.result_button is None


def test_recording_a_shortcut(window, services):
    dialog = ButtonDialog(window, services, window.deck.pages())
    choose(dialog, "keys")
    dialog.show()
    field = next(iter(dialog.inputs.values()))
    field.record.click()
    modifiers = QtCore.Qt.KeyboardModifier
    QtTest.QTest.keyClick(field.record, QtCore.Qt.Key.Key_M, modifiers.ControlModifier | modifiers.ShiftModifier)
    assert field.value() == "ctrl+shift+m"
    dialog.close()


def test_swapping_and_pages(window, monkeypatch):
    first, second = buttons(window)[:2]
    window.grid.keys[0].dropped.emit(0, 1)
    QtWidgets.QApplication.processEvents()
    assert buttons(window)[:2] == [second, first]
    monkeypatch.setattr(window, "_ask", lambda *_a: "R&B")
    window.add_page()
    assert window.page()["name"] == "R&B" and window.tabs.count() == len(window.deck.pages())
    monkeypatch.setattr(QtWidgets.QMessageBox, "question",
                        lambda *_a: QtWidgets.QMessageBox.StandardButton.Yes)
    window.delete_page()
    QtWidgets.QApplication.processEvents()
    assert window.tabs.count() == len(window.deck.pages())
    assert window.page()["name"] != "R&B"


def test_a_taken_port_keeps_the_old_one(window, monkeypatch):
    with socket.socket() as taken:
        taken.bind(("", 0))
        taken.listen()
        window.cfg["port"] = window.server.port
        monkeypatch.setattr(window, "_ask", lambda *_a: taken.getsockname()[1])
        warnings = []
        monkeypatch.setattr(window_module.QtWidgets.QMessageBox, "warning", lambda *a: warnings.append(a[-1]))
        window.change_port()
        assert len(warnings) == 1
        assert window.server.port == window.cfg["port"]
        assert window.server_error == ""


def test_a_click_presses_and_edits_only_while_editing(window, monkeypatch, programs):
    pressed, edited = [], []
    monkeypatch.setattr(window.hub, "press", pressed.append)
    monkeypatch.setattr(ButtonDialog, "exec", lambda dialog: edited.append(dialog.button["id"]) or 0)
    slot = next(i for i, b in enumerate(buttons(window)) if b and b["action"]["type"] == "tuxpad.random")
    key, button = window.grid.keys[slot], buttons(window)[slot]
    QtTest.QTest.mouseClick(key, QtCore.Qt.MouseButton.LeftButton)
    wait_for(lambda: pressed == [button["id"]] and not window.running)
    assert edited == []
    window.edit_toggle.click()
    QtTest.QTest.mouseClick(key, QtCore.Qt.MouseButton.LeftButton)
    assert edited == [button["id"]] and len(pressed) == 1


def test_holding_volume_repeats(window, monkeypatch):
    pressed = []
    monkeypatch.setattr(window.hub, "press", pressed.append)
    slot = next(i for i, b in enumerate(buttons(window)) if b and b["action"]["type"] == "volume.up")
    key = window.grid.keys[slot]
    QtTest.QTest.mousePress(key, QtCore.Qt.MouseButton.LeftButton)
    wait_for(lambda: len(pressed) >= 3)
    QtTest.QTest.mouseRelease(key, QtCore.Qt.MouseButton.LeftButton)
    wait_for(lambda: not window.running)
    count = len(pressed)
    QtTest.QTest.qWait(300)
    assert len(pressed) == count


def test_a_page_button_changes_the_page(window):
    other = window.deck.add_page("Two")
    slot = buttons(window).index(None)
    window.deck.set_button(window.page_id, slot, {"action": {"type": "page", "page": other, "title": "Two"}})
    QtWidgets.QApplication.processEvents()
    QtTest.QTest.mouseClick(window.grid.keys[slot], QtCore.Qt.MouseButton.LeftButton)
    assert window.page()["name"] == "Two"


def test_own_grid(window, monkeypatch):
    def fill(dialog):
        dialog.sides[0].setValue(4)
        dialog.sides[1].setValue(10)
        return QtWidgets.QDialog.DialogCode.Accepted

    monkeypatch.setattr(GridDialog, "exec", fill)
    window.choose_grid()
    QtWidgets.QApplication.processEvents()
    assert window.cfg["shape"] == [4, 10] and len(window.grid.keys) == 40
    assert window.size_box.currentText() == "4 × 10"


def test_nothing_stretches_without_end(window, services):
    window.resize(5000, 5000)
    QtWidgets.QApplication.processEvents()
    assert window.width() < 1000 and window.height() < 800
    key = window.grid.keys[0]
    assert key.width() == key.height() == 150
    dialog = ButtonDialog(window, services, window.deck.pages())
    dialog.show()
    QtWidgets.QApplication.processEvents()
    size = dialog.size()
    dialog.resize(3000, 3000)
    QtWidgets.QApplication.processEvents()
    assert dialog.size() == size
    dialog.close()


def test_accent_is_saved_and_sent_to_the_devices(window):
    events = window.server.subscribe("phone")
    events.get(1)
    window.set_accent("green")
    assert window.cfg["accent"] == "green"
    assert events.get(1) and window.server.style()["accents"]["dark"][0] == "#17a673"
    window.server.unsubscribe(events)
