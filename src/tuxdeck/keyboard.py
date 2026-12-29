import configparser
import ctypes
import ctypes.util
import fcntl
import os
import re
import struct
import threading
import time
from pathlib import Path

DEVICE = "/dev/uinput"
# From linux/uinput.h and linux/input-event-codes.h
UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_DEV_SETUP = 0x405C5503
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502
EV_SYN = 0
EV_KEY = 1
BUS_USB = 3

MODIFIERS = {"ctrl": 29, "shift": 42, "alt": 56, "altgr": 100, "meta": 125}
NAMED_KEYS = {
    "escape": 1, "backspace": 14, "tab": 15, "enter": 28, "space": 57, "capslock": 58, "print": 99, "pause": 119,
    "home": 102, "up": 103, "pageup": 104, "left": 105, "right": 106, "end": 107, "down": 108, "pagedown": 109,
    "insert": 110, "delete": 111, "menu": 127,
    **{f"f{n}": 58 + n for n in range(1, 11)}, "f11": 87, "f12": 88, **{f"f{n}": 170 + n for n in range(13, 25)},
    **{f"num{digit}": code for digit, code in zip("7894561230", (71, 72, 73, 75, 76, 77, 79, 80, 81, 82), strict=True)},
}
# Where the letters and digits are on a US keyboard, for when the real layout can't be read.
US_KEYS = {char: start + index for start, row in ((2, "1234567890-="), (16, "qwertyuiop[]"), (30, "asdfghjkl;'`"),
                                                  (43, "\\zxcvbnm,./")) for index, char in enumerate(row)}


class KeyboardError(Exception):
    """Shortcuts can't be pressed. The message is one of the codes "access", "keys" or a system error."""


def parse(keys):
    """Splits a shortcut like "ctrl+shift+m" into its modifiers and the key. The plus key is written as "plus".

    Raises:
        KeyboardError: If there's no key, or a modifier or key doesn't exist.
    """
    parts = [part.strip().casefold() for part in str(keys).split("+")]
    *modifiers, key = parts
    key = "+" if key == "plus" else key
    if not key or any(modifier not in MODIFIERS for modifier in modifiers):
        raise KeyboardError("keys")
    if len(key) > 1 and key not in NAMED_KEYS and key not in MODIFIERS:
        raise KeyboardError("keys")
    return modifiers, key


def current_layout():
    """The keyboard layout and variant, from KDE's settings or the system's. US if none is set."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read(config / "kxkbrc", "utf-8")
        section = parser["Layout"]
        if section.get("LayoutList"):
            return section["LayoutList"].split(",")[0], (section.get("VariantList") or "").split(",")[0]
    except (configparser.Error, KeyError, UnicodeDecodeError):
        pass
    if os.environ.get("XKB_DEFAULT_LAYOUT"):
        return os.environ["XKB_DEFAULT_LAYOUT"].split(",")[0], os.environ.get("XKB_DEFAULT_VARIANT", "").split(",")[0]
    for path, layout, variant in (
        ("/etc/X11/xorg.conf.d/00-keyboard.conf", r'"XkbLayout"\s+"([^",]+)', r'"XkbVariant"\s+"([^",]+)'),
        ("/etc/default/keyboard", r'XKBLAYOUT="?([^",\s]+)', r'XKBVARIANT="?([^",\s]+)'),
    ):
        try:
            text = Path(path).read_text("utf-8")
        except OSError:
            continue
        found = re.search(layout, text)
        if found:
            extra = re.search(variant, text)
            return found[1], extra[1] if extra else ""
    return "us", ""


class _Names(ctypes.Structure):
    _fields_ = [(name, ctypes.c_char_p) for name in ("rules", "model", "layout", "variant", "options")]


def read_layout(layout, variant=""):
    """Where each character is on the given layout, read with libxkbcommon.

    Returns:
        Character to (key code, modifiers it needs), or None if the library or the layout is missing.
    """
    try:
        xkb = ctypes.CDLL(ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0")
    except OSError:
        return None
    for name, result, arguments in (
        ("xkb_context_new", ctypes.c_void_p, [ctypes.c_int]),
        ("xkb_keymap_new_from_names", ctypes.c_void_p, [ctypes.c_void_p, ctypes.POINTER(_Names), ctypes.c_int]),
        ("xkb_keymap_key_get_syms_by_level", ctypes.c_int, [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                                            ctypes.c_uint32, ctypes.POINTER(
                                                                ctypes.POINTER(ctypes.c_uint32))]),
        ("xkb_keysym_to_utf32", ctypes.c_uint32, [ctypes.c_uint32]),
        ("xkb_keymap_unref", None, [ctypes.c_void_p]),
        ("xkb_context_unref", None, [ctypes.c_void_p]),
    ):
        function = getattr(xkb, name)
        function.restype, function.argtypes = result, arguments
    context = xkb.xkb_context_new(0)
    if not context:
        return None
    keymap = xkb.xkb_keymap_new_from_names(context, _Names(b"evdev", b"pc105", layout.encode(), variant.encode(), None),
                                           0)
    chars = {}
    if keymap:
        symbols = ctypes.POINTER(ctypes.c_uint32)()
        for level, modifiers in enumerate(((), ("shift",), ("altgr",))):
            for code in range(1, 90):
                # XKB counts the kernel's key codes from 8.
                if xkb.xkb_keymap_key_get_syms_by_level(keymap, code + 8, 0, level, ctypes.byref(symbols)) != 1:
                    continue
                value = xkb.xkb_keysym_to_utf32(symbols[0])
                if value > 32 and code not in (71, 72, 73, 75, 76, 77, 79, 80, 81, 82, 55, 74, 78, 83):
                    chars.setdefault(chr(value), (code, modifiers))
        xkb.xkb_keymap_unref(keymap)
    xkb.xkb_context_unref(context)
    return chars or None


def key_codes(keys, chars=None):
    """The kernel key codes for a shortcut, modifiers first.

    Args:
        keys: A shortcut like "ctrl+z".
        chars: The layout from read_layout(), so that Z is found where the user's keyboard has it.

    Raises:
        KeyboardError: If the shortcut can't be typed on this layout.
    """
    modifiers, key = parse(keys)
    if key in NAMED_KEYS or key in MODIFIERS:
        code, extra = NAMED_KEYS.get(key) or MODIFIERS[key], ()
    elif chars and key in chars:
        code, extra = chars[key]
    elif not chars and key in US_KEYS:
        code, extra = US_KEYS[key], ()
    else:
        raise KeyboardError("keys")
    wanted = dict.fromkeys([*modifiers, *extra])
    return [MODIFIERS[modifier] for modifier in wanted] + [code]


class Keyboard:
    """A virtual keyboard at the kernel, so shortcuts work the same on X11 and Wayland and in every program."""

    def __init__(self, device=DEVICE):
        self.device = device
        self.fd = None
        self.lock = threading.Lock()

    def available(self):
        return os.access(self.device, os.W_OK)

    def _open(self):
        """Creates the keyboard, once.

        Raises:
            KeyboardError: "access" if this user may not use uinput.
        """
        if self.fd is not None:
            return
        try:
            fd = os.open(self.device, os.O_WRONLY | os.O_NONBLOCK)
        except (PermissionError, FileNotFoundError) as e:
            raise KeyboardError("access") from e
        except OSError as e:
            raise KeyboardError(str(e)) from e
        try:
            fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
            for code in range(1, 249):
                fcntl.ioctl(fd, UI_SET_KEYBIT, code)
            fcntl.ioctl(fd, UI_DEV_SETUP, struct.pack("HHHH80sI", BUS_USB, 0x1209, 0x7D3C, 1, b"TuxDeck keyboard", 0))
            fcntl.ioctl(fd, UI_DEV_CREATE)
        except OSError as e:
            os.close(fd)
            raise KeyboardError(str(e)) from e
        self.fd = fd
        # The desktop needs a moment to notice a new keyboard. Keys pressed before that are lost.
        time.sleep(0.7)

    def _emit(self, kind, code, value):
        os.write(self.fd, struct.pack("llHHi", 0, 0, kind, code, value))

    def press(self, codes):
        """Presses the keys in order and releases them the other way round.

        Raises:
            KeyboardError: If the keyboard can't be created.
        """
        with self.lock:
            self._open()
            pressed = []
            try:
                for code in codes:
                    self._emit(EV_KEY, code, 1)
                    self._emit(EV_SYN, 0, 0)
                    pressed.append(code)
                    time.sleep(0.01)
            finally:
                # Also after an error, a key that stays down would block the real keyboard.
                for code in reversed(pressed):
                    self._emit(EV_KEY, code, 0)
                    self._emit(EV_SYN, 0, 0)

    def close(self):
        """Removes the virtual keyboard."""
        with self.lock:
            if self.fd is not None:
                fcntl.ioctl(self.fd, UI_DEV_DESTROY)
                os.close(self.fd)
                self.fd = None
