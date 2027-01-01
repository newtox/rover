import json

import pytest

from rover import config
from rover.config import SLOTS, Deck, DeckError, normalize


def filled(page):
    return [slot for slot, button in enumerate(page["buttons"]) if button]


@pytest.mark.parametrize("stored", [None, [], "x", {"pages": "x", "shape": [99, 1], "port": "80", "window": [0]},
                                    {"pages": [{"buttons": [1, {"action": 5}, {"action": {"type": 3}}]}, 7]}])
def test_broken_configs_still_load(stored):
    cfg = normalize(stored)
    assert cfg["pages"] and cfg["shape"] == [3, 5] and cfg["port"] == 8790
    assert all(len(page["buttons"]) == SLOTS for page in cfg["pages"])


def test_config_survives_saving_and_is_private(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path / "c")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "c" / "config.json")
    cfg = config.load_config()
    config.save_config(cfg)
    assert config.load_config() == cfg
    assert (tmp_path / "c" / "config.json").stat().st_mode & 0o777 == 0o600


def test_unreadable_config_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    (tmp_path / "config.json").write_text('{"pages": [', "utf-8")
    config.load_config()
    assert (tmp_path / "config.json.broken").read_text("utf-8") == '{"pages": ['


def test_buttons_are_set_swapped_and_deleted(deck):
    calls = []
    deck.listeners.append(lambda: calls.append(1))
    page = deck.pages()[0]
    button = page["buttons"][0]
    deck.swap(page["id"], 0, 14)
    assert deck.pages()[0]["buttons"][14] == button and deck.pages()[0]["buttons"][0] is None
    deck.set_button(page["id"], 14, None)
    assert deck.button(button["id"]) is None
    deck.set_button(page["id"], 3, {"label": "x" * 99, "color": "red", "action": {"type": "media.play"}})
    new = deck.pages()[0]["buttons"][3]
    assert len(new["label"]) == 40 and new["color"] == "" and len(calls) == 3


def test_a_copied_button_gets_its_own_id(deck):
    page = deck.pages()[0]
    deck.set_button(page["id"], 20, page["buttons"][0])
    ids = [button["id"] for button in deck.pages()[0]["buttons"] if button]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("slot", [-1, SLOTS, "1", None, True])
def test_places_outside_the_page_are_refused(deck, slot):
    with pytest.raises(DeckError):
        deck.set_button(deck.pages()[0]["id"], slot, None)


def test_pages(deck):
    first = deck.pages()[0]["id"]
    with pytest.raises(DeckError):
        deck.delete_page(first)
    second = deck.add_page("Game")
    deck.move_page(second, -1)
    assert [page["id"] for page in deck.pages()] == [second, first]
    deck.rename_page(second, " Stream ")
    assert deck.pages()[0]["name"] == "Stream"
    deck.delete_page(first)
    assert len(deck.pages()) == 1 and filled(deck.pages()[0]) == []


def test_smaller_grid_keeps_the_hidden_buttons():
    saved = []
    deck = Deck(normalize({}), save=lambda cfg: saved.append(json.loads(json.dumps(cfg))))
    before = filled(deck.pages()[0])
    deck.set_shape(2, 3)
    assert filled(deck.pages()[0]) == before and saved[-1]["shape"] == [2, 3]


def test_grids_of_any_size(deck):
    deck.set_shape(4, 10)
    assert deck.cfg["shape"] == [4, 10] == normalize(deck.cfg)["shape"]
    deck.set_button(deck.pages()[0]["id"], 39, {"action": {"type": "media.play"}})
    for shape in ((0, 3), (3, 11), (True, 2), ("3", 3)):
        with pytest.raises(DeckError):
            deck.set_shape(*shape)


@pytest.mark.parametrize("prefix", [("orbit", "soundpad", "equinox"), ("tuxstudio", "tuxpad", "tuxmeeter")])
@pytest.mark.parametrize("entry", ["soundpad_linux.desktop", "tuxpad.desktop"])
def test_buttons_from_before_the_programs_were_renamed(prefix, entry):
    old = [{"type": f"{prefix[0]}.scene", "scene": "Game"}, {"type": f"{prefix[1]}.play", "sound": "7"},
           {"type": f"{prefix[2]}.switch"}, {"type": "program", "program": entry}, {"type": "media.play"}]
    cfg = normalize({"pages": [{"name": "A", "buttons": [{"action": action} for action in old]}]})
    assert [button["action"] for button in cfg["pages"][0]["buttons"] if button] == [
        {"type": "orbit.scene", "scene": "Game"}, {"type": "meteor.play", "sound": "7"},
        {"type": "equinox.switch"}, {"type": "program", "program": "meteor.desktop"}, {"type": "media.play"}]


def test_button_for_the_stream_becomes_one_for_b2():
    button = config.clean_button({"action": {"type": "translator.audience"}})
    assert button["action"] == {"type": "translator.output", "output": "B2"}
