import fcntl
import os
import shutil
import socket
import tempfile
import time

from . import __version__, desktop_entry
from .constants import CONFIG_DIR, CONFIG_FILE, RUNTIME_DIR

# Rover was called TuxDeck up to version 0.1.
OLD_ID = "tuxdeck"
OLD_NAME = "TuxDeck"


def _old_version_running():
    """Whether TuxDeck still holds the lock that allows only one of it."""
    try:
        fd = os.open(RUNTIME_DIR / f"{OLD_ID}.lock", os.O_RDWR)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        os.close(fd)
    return False


def _ask_to_quit():
    """Asks TuxDeck to make way for a newer version, like an update does."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(2)
            sock.connect(os.path.join(tempfile.gettempdir(), f"{OLD_ID}-{os.getuid()}"))
            sock.sendall(f"show {__version__}\n".encode())
            sock.recv(64)
    except OSError:
        pass


def stop_old_version(seconds=20.0):
    """Quits TuxDeck, because both would use the same port. Returns whether it's gone."""
    if not _old_version_running():
        return True
    _ask_to_quit()
    deadline = time.monotonic() + seconds
    while _old_version_running():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.2)
    return True


def take_over_config():
    """Copies the buttons, paired devices and settings from TuxDeck on the first start. The old folder stays as it is.
    Returns whether there was something to copy.
    """
    folder = CONFIG_DIR.with_name(OLD_ID)
    if CONFIG_FILE.exists() or not (folder / CONFIG_FILE.name).is_file():
        return False
    shutil.copytree(folder, CONFIG_DIR, dirs_exist_ok=True)
    return True


def take_over_entries(icon_source):
    """Replaces the autostart entry, and the menu entry an AppImage created, from under the old name."""
    autostart = desktop_entry.autostart_path().with_name(f"{OLD_ID}.desktop")
    if autostart.is_file():
        desktop_entry.enable_autostart()
        autostart.unlink()
    appimage = os.environ.get("APPIMAGE")
    menu = desktop_entry.entry_path().with_name(f"{OLD_ID}.desktop")
    if appimage and menu.is_file() and "X-AppImage-Version=" in menu.read_text("utf-8"):
        desktop_entry.install(appimage, icon_source)
        menu.unlink()
        desktop_entry.icon_path().with_name(f"{OLD_ID}.png").unlink(missing_ok=True)
