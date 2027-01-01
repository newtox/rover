import time

import pytest

from rover import actions, keyboard, media, programs
from rover.actions import ACTIONS, check, choices, describe, run
from rover.config import DeckError, clean_button
from rover.hub import Hub
from rover.ui.icons import KEY_ICONS


def test_every_action_has_an_icon_a_name_and_known_sources():
    known = {"orbit", "meteor", "equinox", "translator", "media", "volume", "output", "input"}
    for name, kind in ACTIONS.items():
        assert kind.icon in KEY_ICONS, name
        assert kind.label() and set(kind.sources) <= known, name


@pytest.mark.parametrize("action", [
    {"type": "nope"}, {"type": "orbit.scene"}, {"type": "orbit.scene", "scene": " "}, {"type": "link", "url": "https://"},
    {"type": "link", "url": "file:///etc/passwd"}, {"type": "link", "url": "javascript:alert(1)"},
    {"type": "keys", "keys": "ctrl+"}, {"type": "keys", "keys": "hyper+x"},
    {"type": "orbit.volume", "channel": "mic", "step": "loud"},
])
def test_incomplete_or_dangerous_actions_are_refused(action):
    with pytest.raises(DeckError):
        check(action)


def test_check_keeps_only_what_the_action_needs():
    assert check({"type": "orbit.scene", "scene": "Game", "title": "Game", "evil": 1}) == {
        "type": "orbit.scene", "scene": "Game", "title": "Game"}
    assert check({"type": "orbit.volume", "channel": "mic", "step": "-1,5"})["step"] == -1.5


def test_labels():
    assert describe({"type": "orbit.scene", "scene": "Game", "title": "Game"}) == "Game"
    assert describe({"type": "link", "url": "https://www.twitch.tv/newtox_"}) == "twitch.tv"
    assert describe({"type": "keys", "keys": "ctrl+shift+m"}) == "Ctrl+Shift+M"
    assert describe({"type": "gone"}) == "?"


def test_choices_come_from_the_programs(programs, services):
    assert choices(services, "orbit.scene", "scene") == [{"value": "Game", "text": "Game"},
                                                         {"value": "Pause", "text": "Pause"}]
    assert choices(services, "meteor.play", "sound")[0] == {"value": "8", "text": "Airhorn", "group": "Memes"}
    assert {"value": "HW1:solo", "text": "HW1 · Rode: Solo"} in choices(services, "equinox.switch", "switch")
    assert choices(services, "equinox.route", "route") == [{"value": "HW1>B1", "text": "HW1 · Rode → B1"}]
    assert choices(services, "orbit.scene", "nope") == [] and choices(services, None, None) == []


@pytest.mark.parametrize("action, program, request_", [
    ({"type": "orbit.scene", "scene": "Pause"}, "orbit", {"command": "scene", "args": {"scene": "Pause"}}),
    ({"type": "orbit.stream"}, "orbit", {"command": "start-stream", "args": {}}),
    ({"type": "orbit.recording"}, "orbit", {"command": "stop-recording", "args": {}}),
    ({"type": "orbit.mute", "channel": "mic"}, "orbit", {"command": "mute", "args": {"channel": "mic"}}),
    ({"type": "orbit.volume", "channel": "mic", "step": -2}, "orbit",
     {"command": "volume", "args": {"channel": "mic", "db": -5.0}}),
    ({"type": "meteor.play", "sound": "7"}, "meteor", {"cmd": "play", "id": 7}),
    ({"type": "equinox.route", "route": "HW1>B1"}, "equinox", {"command": "route", "channel": "HW1", "bus": "B1"}),
    ({"type": "equinox.gain", "channel": "B1", "step": 2}, "equinox",
     {"command": "gain", "channel": "B1", "step": 2.0}),
])
def test_actions_send_the_right_request(programs, services, action, program, request_):
    run(services, action)
    deadline = time.monotonic() + 2
    while request_ not in programs[program].requests and time.monotonic() < deadline:
        time.sleep(0.01)
    assert request_ in programs[program].requests


def test_errors_say_what_is_wrong(services, tmp_path, monkeypatch):
    from rover.clients import Orbit
    monkeypatch.setattr(Orbit, "path", lambda self: tmp_path / "nothing")
    with pytest.raises(DeckError, match="Orbit isn't running"):
        run(services, {"type": "orbit.stream"})
    monkeypatch.setattr(actions.keyboard, "current_layout", lambda: ("de", ""))
    services.keyboard = keyboard.Keyboard(str(tmp_path / "uinput"))
    with pytest.raises(DeckError, match="README"):
        run(services, {"type": "keys", "keys": "f13"})


def states(deck, services, *button_actions):
    page = deck.pages()[0]["id"]
    for slot, action in enumerate(button_actions):
        deck.set_button(page, slot, clean_button({"action": action}))
    hub = Hub(deck, services)
    hub.refresh()
    buttons = deck.pages()[0]["buttons"]
    return hub, [hub.states[buttons[slot]["id"]] for slot in range(len(button_actions))]


def test_states_show_what_is_on(programs, services, deck, monkeypatch):
    monkeypatch.setattr(media, "muted", lambda kind: kind == "source")
    monkeypatch.setattr(media, "volume", lambda: 42)
    _hub, found = states(
        deck, services, {"type": "orbit.scene", "scene": "Game"}, {"type": "orbit.scene", "scene": "Old"},
        {"type": "orbit.source", "source": "Webcam"}, {"type": "orbit.recording"},
        {"type": "meteor.play", "sound": "7"}, {"type": "equinox.switch", "switch": "HW1:mute"},
        {"type": "equinox.route", "route": "HW1>B1"}, {"type": "media.play"}, {"type": "volume.up"},
        {"type": "volume.mic"}, {"type": "page", "page": "x"})
    assert found == [{"on": True}, {"missing": True}, {"on": True}, {"on": True, "text": "1:15"}, {"on": True},
                     {"on": True}, {"on": True}, {"on": True, "text": "Song"}, {"text": "42 %"}, {"on": True}, {}]


def test_closed_programs_gray_out_their_buttons(services, deck, tmp_path, monkeypatch):
    from rover.clients import Orbit
    monkeypatch.setattr(Orbit, "path", lambda self: tmp_path / "nothing")
    assert states(deck, services, {"type": "orbit.stream"})[1] == [{"missing": True}]


def test_an_old_program_is_only_asked_once(programs, services, deck):
    # Equinox before 0.9.0 shows its window for everything it doesn't understand.
    programs["equinox"].answer = lambda request: b"shown\n"
    hub, found = states(deck, services, {"type": "equinox.switch", "switch": "HW1:mute"})
    hub.refresh()
    hub.refresh()
    assert found == [{"missing": True}] and len(programs["equinox"].requests) == 1
    with pytest.raises(DeckError, match="0.10.0"):
        run(services, {"type": "equinox.switch", "switch": "HW1:mute"})


def test_only_needed_programs_are_asked(programs, services, deck):
    page = deck.pages()[0]
    for slot, button in enumerate(page["buttons"]):
        if button:
            deck.set_button(page["id"], slot, None)
    states(deck, services, {"type": "meteor.stop"})
    assert programs["meteor"].requests and not programs["orbit"].requests


# Keyboard

def test_layout_decides_where_z_is():
    german = keyboard.read_layout("de")
    if german is None:
        pytest.skip("libxkbcommon is missing")
    assert keyboard.key_codes("ctrl+z", german) == [29, 21]
    assert keyboard.key_codes("ctrl+z", keyboard.read_layout("us")) == [29, 44]
    assert keyboard.key_codes("ctrl+shift+m", german) == [29, 42, 50]
    assert keyboard.key_codes("altgr+q", german) == [100, 16]
    assert keyboard.key_codes("@", german) == [100, 16]
    with pytest.raises(keyboard.KeyboardError):
        keyboard.key_codes("ñ", german)


def test_keys_without_a_layout():
    assert keyboard.key_codes("meta+plus", {"+": (27, ())}) == [125, 27]
    assert keyboard.key_codes("f13") == [183] and keyboard.key_codes("ctrl+c") == [29, 46]
    assert keyboard.key_codes("meta") == [125]


def test_kde_layout_is_used(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "kxkbrc").write_text("[Layout]\nLayoutList=de,us\nVariantList=nodeadkeys,\n", "utf-8")
    assert keyboard.current_layout() == ("de", "nodeadkeys")


def test_keys_are_pressed_and_released_in_order(monkeypatch):
    board = keyboard.Keyboard()
    board.fd = 1
    events = []
    monkeypatch.setattr(board, "_emit", lambda kind, *event: kind == keyboard.EV_KEY and events.append(event))
    board.press([29, 42, 50])
    assert events == [(29, 1), (42, 1), (50, 1), (50, 0), (42, 0), (29, 0)]


# Programs

def test_menu_entries(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "none"))
    folder = tmp_path / "applications" / "kde"
    folder.mkdir(parents=True)
    entry = "[Desktop Entry]\nType=Application\nName=Files\nName[de]=Dateien\n"
    entry += "Exec=\"/opt/My Files/run\" --new %U --p=50%%\n"
    (folder / "files.desktop").write_text(entry, "utf-8")
    (folder / "hidden.desktop").write_text(entry + "NoDisplay=true\n", "utf-8")
    (folder / "broken.desktop").write_text("nonsense", "utf-8")
    found = programs.entries("de")
    assert found["kde-files.desktop"]["name"] == "Dateien"
    assert found["kde-files.desktop"]["command"] == ["/opt/My Files/run", "--new", "--p=50%"]
    assert "kde-hidden.desktop" not in found and "kde-broken.desktop" not in found


def test_started_programs_get_the_original_environment(monkeypatch):
    monkeypatch.setenv("APPDIR", "/tmp/.mount_x")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/.mount_x/lib")
    monkeypatch.setenv("QT_QPA_PLATFORMTHEME", "xdgdesktopportal")
    monkeypatch.setenv("ROVER_PLATFORMTHEME", "unset")
    env = programs.child_environment()
    assert not {"APPDIR", "LD_LIBRARY_PATH", "QT_QPA_PLATFORMTHEME", "ROVER_PLATFORMTHEME"} & env.keys()
    monkeypatch.setenv("ROVER_PLATFORMTHEME", "qt6ct")
    assert programs.child_environment()["QT_QPA_PLATFORMTHEME"] == "qt6ct"


def test_volume_stays_between_0_and_100(monkeypatch):
    calls = []
    monkeypatch.setattr(media, "pactl", lambda *args: calls.append(args))
    for current, step in ((98, 4), (2, -4), (130, 4), (130, -4), (50, 4)):
        monkeypatch.setattr(media, "volume", lambda current=current: current)
        media.change_volume(step)
    assert [call[-1] for call in calls] == ["100%", "0%", "130%", "126%", "54%"]


def test_translator_buttons(translator, services, deck):
    assert choices(services, "translator.toggle", "language") == [
        {"value": "en", "text": "Englisch"}, {"value": "ja", "text": "Japanisch"}]
    run(services, {"type": "translator.toggle", "language": "en"})
    assert translator[-1] == ("toggle", {"lang": "en"})
    assert choices(services, "translator.output", "output") == [
        {"value": "B1", "text": "Equinox-B1 · Main Mic"}, {"value": "B2", "text": "Equinox-B2"}]
    run(services, {"type": "translator.output", "output": "B2"})
    assert translator[-1] == ("output", {"only": "B2"})
    run(services, {"type": "translator.listen"})
    assert translator[-1] == ("listen", {})
    with pytest.raises(DeckError, match="own language"):
        run(services, {"type": "translator.toggle", "language": "de"})
    _, found = states(deck, services, {"type": "translator.toggle", "language": "ja"},
                      {"type": "translator.toggle", "language": "en"}, {"type": "translator.test", "language": "ja"},
                      {"type": "translator.output", "output": "B2"}, {"type": "translator.output", "output": "B3"},
                      {"type": "translator.listen"})
    assert found == [{"on": True, "text": "0:42"}, {"on": False}, {"on": False}, {"on": False}, {"missing": True},
                     {"on": True}]


def test_translator_buttons_without_the_translator(services, deck, monkeypatch):
    monkeypatch.setattr(services.translator, "port", 1)
    assert choices(services, "translator.toggle", "language") == []
    with pytest.raises(DeckError, match="Pulsar isn't running"):
        run(services, {"type": "translator.toggle", "language": "en"})
    assert states(deck, services, {"type": "translator.toggle", "language": "ja"})[1] == [{"missing": True}]
