import copy
import json
import os
import re
import secrets
import threading

from .accents import ACCENTS, DEFAULT_ACCENT
from .constants import CONFIG_DIR, CONFIG_FILE, DEFAULT_PORT
from .i18n import tr

THEMES = ("dark", "light", "system")
SHAPES = ((2, 3), (2, 4), (3, 4), (3, 5), (4, 6), (4, 8))
MAX_SIDE = 10
# The names the other programs had when older decks were made.
OLD_ACTIONS = {"tuxstudio": "orbit", "soundpad": "meteor", "tuxpad": "meteor", "tuxmeeter": "equinox"}
OLD_PROGRAMS = {
    "de.newtox.TuxStudio.desktop": "de.newtox.Orbit.desktop",
    "soundpad_linux.desktop": "meteor.desktop",
    "tuxpad.desktop": "meteor.desktop",
    "tuxmeeter.desktop": "equinox.desktop",
}
MAX_PAGES = 20
MAX_LABEL = 40
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
DEFAULTS = {
    "language": "en",
    "theme": "dark",
    "accent": DEFAULT_ACCENT,
    "port": DEFAULT_PORT,
    "shape": [3, 5],
    "pages": [],
    "devices": [],
    "window": None,
    "close_to_tray": True,
    "menu_entry_asked": False,
    "update_check": True,
    "skipped_version": "",
}
SLOTS = MAX_SIDE * MAX_SIDE


def valid_shape(shape):
    """Whether this is a grid as [rows, columns]. Besides SHAPES, any size up to MAX_SIDE each way is fine."""
    return (isinstance(shape, list | tuple) and len(shape) == 2
            and all(type(side) is int and 1 <= side <= MAX_SIDE for side in shape))


def new_id():
    """A short random ID for pages, buttons and devices."""
    return secrets.token_hex(5)


def starter_buttons():
    """The buttons of the first page on a fresh install, so there is something to press right away."""
    return [
        {"action": {"type": "orbit.stream"}, "color": "#ef4b5c"},
        {"action": {"type": "orbit.recording"}, "color": "#ef4b5c"},
        {"action": {"type": "orbit.mute", "channel": "mic"}},
        {"action": {"type": "meteor.stop"}},
        {"action": {"type": "meteor.random"}},
        {"action": {"type": "media.previous"}},
        {"action": {"type": "media.play"}},
        {"action": {"type": "media.next"}},
        {"action": {"type": "volume.down"}},
        {"action": {"type": "volume.up"}},
        {"action": {"type": "volume.mute"}},
    ]


def clean_button(raw):
    """Takes the known fields of a button from the config file or a device, with values of the right type.
    Which actions exist and what they need is checked by actions.check(), not here.
    Returns None if it isn't a button.
    """
    if not isinstance(raw, dict) or not isinstance(raw.get("action"), dict):
        return None
    action = {str(key): value for key, value in raw["action"].items()
              if isinstance(value, str | int | float | bool) and len(str(value)) <= 2000}
    if not isinstance(action.get("type"), str):
        return None
    group, dot, name = action["type"].partition(".")
    action["type"] = OLD_ACTIONS.get(group, group) + dot + name
    if action["type"] == "translator.audience":
        # It always meant B2 before the output could be chosen.
        action.update(type="translator.output", output="B2")
    if action["type"] == "program":
        action["program"] = OLD_PROGRAMS.get(action.get("program"), action.get("program", ""))
    color = raw.get("color")
    return {
        "id": raw["id"] if isinstance(raw.get("id"), str) and raw["id"] else new_id(),
        "label": str(raw.get("label") or "").strip()[:MAX_LABEL],
        "icon": str(raw.get("icon") or "").strip()[:40],
        "color": color.lower() if isinstance(color, str) and COLOR.fullmatch(color) else "",
        "action": action,
    }


def clean_page(raw):
    """A page with exactly SLOTS places, each a button or None."""
    buttons = raw.get("buttons") if isinstance(raw.get("buttons"), list) else []
    buttons = [clean_button(button) for button in buttons[:SLOTS]]
    return {
        "id": raw["id"] if isinstance(raw.get("id"), str) and raw["id"] else new_id(),
        "name": str(raw.get("name") or "").strip()[:MAX_LABEL] or "Deck",
        "buttons": buttons + [None] * (SLOTS - len(buttons)),
    }


def clean_device(raw):
    """A paired device, or None if it has no ID or token."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not isinstance(raw.get("token"), str):
        return None
    return {"id": raw["id"], "token": raw["token"], "name": str(raw.get("name") or "")[:MAX_LABEL] or "?",
            "edit": bool(raw.get("edit", True)), "added": str(raw.get("added") or "")}


def normalize(stored):
    """Takes the valid values from the stored config over the defaults, so an old or broken file still loads."""
    cfg = copy.deepcopy(DEFAULTS)
    if not isinstance(stored, dict):
        stored = {}
    for key in ("language", "skipped_version"):
        if isinstance(stored.get(key), str):
            cfg[key] = stored[key]
    for key in ("close_to_tray", "menu_entry_asked", "update_check"):
        cfg[key] = bool(stored.get(key, cfg[key]))
    if stored.get("theme") in THEMES:
        cfg["theme"] = stored["theme"]
    if stored.get("accent") in ACCENTS:
        cfg["accent"] = stored["accent"]
    port = stored.get("port")
    if isinstance(port, int) and 1024 <= port <= 65535:
        cfg["port"] = port
    if valid_shape(stored.get("shape")):
        cfg["shape"] = list(stored["shape"])
    window = stored.get("window")
    if isinstance(window, list) and len(window) == 2 and all(isinstance(v, int) and v > 0 for v in window):
        cfg["window"] = list(window)
    pages = stored.get("pages") if isinstance(stored.get("pages"), list) else []
    cfg["pages"] = [clean_page(page) for page in pages[:MAX_PAGES] if isinstance(page, dict)]
    if not cfg["pages"]:
        cfg["pages"] = [clean_page({"name": "Deck", "buttons": starter_buttons()})]
    devices = stored.get("devices") if isinstance(stored.get("devices"), list) else []
    cfg["devices"] = [device for device in map(clean_device, devices) if device]
    return cfg


def load_config():
    """Loads the config file, or the defaults if it's missing. A file that can't be read is kept as
    config.json.broken, because the next save would overwrite it.
    """
    try:
        text = CONFIG_FILE.read_text("utf-8")
    except OSError:
        return normalize({})
    try:
        return normalize(json.loads(text))
    except ValueError:
        CONFIG_FILE.replace(CONFIG_FILE.with_suffix(".json.broken"))
        return normalize({})


def save_config(cfg):
    """Saves the config, only readable by the user because it holds the devices' tokens.
    Writes to a temporary file first, so a crash can't leave a half-written config.
    """
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    tmp.replace(CONFIG_FILE)


class DeckError(Exception):
    """Something the user asked for doesn't work. The message is shown as it is."""


class Deck:
    """The pages and buttons. The window and the devices edit them at the same time, so every change
    goes through here. Listeners are called after each change, from the thread that made it.
    """

    def __init__(self, cfg, save=save_config):
        self.cfg = cfg
        self.lock = threading.RLock()
        self.listeners = []
        self.save = save

    def changed(self):
        with self.lock:
            self.save(self.cfg)
        for listener in list(self.listeners):
            listener()

    def pages(self):
        """A copy of all pages, safe to read while others edit."""
        with self.lock:
            return copy.deepcopy(self.cfg["pages"])

    def _page(self, page_id):
        for page in self.cfg["pages"]:
            if page["id"] == page_id:
                return page
        raise DeckError(tr("This page doesn't exist any more."))

    def button(self, button_id):
        """A copy of the button with this ID, or None if it was deleted."""
        with self.lock:
            for page in self.cfg["pages"]:
                for button in page["buttons"]:
                    if button and button["id"] == button_id:
                        return copy.deepcopy(button)
        return None

    @staticmethod
    def _slot(slot):
        if not isinstance(slot, int) or isinstance(slot, bool) or not 0 <= slot < SLOTS:
            raise DeckError(tr("This place doesn't exist."))
        return slot

    def set_button(self, page_id, slot, button):
        """Puts a button into a place on the page, or empties the place if button is None."""
        if button is not None:
            button = clean_button(button)
            if button is None:
                raise DeckError(tr("This isn't a button."))
        with self.lock:
            buttons = self._page(page_id)["buttons"]
            slot = self._slot(slot)
            taken = {b["id"] for page in self.cfg["pages"] for b in page["buttons"] if b and b is not buttons[slot]}
            if button and button["id"] in taken:
                button["id"] = new_id()
            buttons[slot] = button
        self.changed()

    def swap(self, page_id, first, second):
        """Swaps two places on the page. That also moves a button to an empty place."""
        with self.lock:
            buttons = self._page(page_id)["buttons"]
            first, second = self._slot(first), self._slot(second)
            buttons[first], buttons[second] = buttons[second], buttons[first]
        self.changed()

    def add_page(self, name):
        """Adds an empty page at the end and returns its ID."""
        with self.lock:
            if len(self.cfg["pages"]) >= MAX_PAGES:
                raise DeckError(tr("There can't be more than {n} pages.", n=MAX_PAGES))
            page = clean_page({"name": name})
            self.cfg["pages"].append(page)
        self.changed()
        return page["id"]

    def rename_page(self, page_id, name):
        name = str(name).strip()[:MAX_LABEL]
        if not name:
            raise DeckError(tr("The page needs a name."))
        with self.lock:
            self._page(page_id)["name"] = name
        self.changed()

    def move_page(self, page_id, step):
        """Moves the page to the left (-1) or to the right (1)."""
        with self.lock:
            pages = self.cfg["pages"]
            index = pages.index(self._page(page_id))
            target = max(0, min(len(pages) - 1, index + step))
            pages.insert(target, pages.pop(index))
        self.changed()

    def delete_page(self, page_id):
        """Deletes the page with its buttons. One page always stays."""
        with self.lock:
            if len(self.cfg["pages"]) == 1:
                raise DeckError(tr("The last page has to stay."))
            self.cfg["pages"].remove(self._page(page_id))
        self.changed()

    def set_shape(self, rows, columns):
        """Changes how many buttons a page shows. Buttons beyond that are kept and come back with a bigger one."""
        if not valid_shape((rows, columns)):
            raise DeckError(tr("This size doesn't exist."))
        with self.lock:
            self.cfg["shape"] = [rows, columns]
        self.changed()
