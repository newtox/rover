import configparser
import os
import shlex
import shutil
import subprocess
from pathlib import Path

from .updater import clean_environment


def folders():
    """The folders with application menu entries, the user's own first."""
    home = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    shared = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    extra = [Path.home() / ".local/share/flatpak/exports/share", "/var/lib/flatpak/exports/share"]
    paths = [Path(folder) / "applications" for folder in [home, *shared.split(":"), *extra] if str(folder)]
    return list(dict.fromkeys(paths))


def read_entry(path, language="en"):
    """Reads an application menu entry.

    Returns:
        A dict with name, command (without the placeholders for files) and folder, or None if it isn't
        a program for the menu.
    """
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    parser.optionxform = str
    try:
        parser.read_string(Path(path).read_text("utf-8"))
        entry = parser["Desktop Entry"]
        if entry.get("Type") != "Application" or "true" in (
                entry.get("NoDisplay", "").lower(), entry.get("Hidden", "").lower(), entry.get("Terminal", "").lower()):
            return None
        command = [part.replace("%%", "%") for part in shlex.split(entry["Exec"])
                   if not (len(part) == 2 and part[0] == "%" and part != "%%")]
    except (OSError, configparser.Error, KeyError, ValueError):
        return None
    if not command:
        return None
    return {"name": entry.get(f"Name[{language}]") or entry.get("Name") or Path(path).stem, "command": command,
            "folder": entry.get("Path") or None}


def entries(language="en"):
    """All programs from the application menu, by the file name of their entry. The user's own entries
    replace the system's.
    """
    found = {}
    for folder in folders():
        for path in sorted(folder.rglob("*.desktop")) if folder.is_dir() else []:
            key = str(path.relative_to(folder)).replace("/", "-")
            if key not in found:
                found[key] = read_entry(path, language)
    return {key: entry for key, entry in found.items() if entry}


def child_environment():
    """The environment for programs started from here, without what only the AppImage needs."""
    env = clean_environment(os.environ)
    theme = env.pop("TUXDECK_PLATFORMTHEME", None)
    if theme == "unset":
        env.pop("QT_QPA_PLATFORMTHEME", None)
    elif theme is not None:
        env["QT_QPA_PLATFORMTHEME"] = theme
    return env


def start(command, folder=None):
    """Starts a program on its own, so it keeps running when TuxDeck quits.

    Raises:
        OSError: If it can't be started.
    """
    subprocess.Popen(command, cwd=folder if folder and os.path.isdir(folder) else Path.home(),
                     env=child_environment(), start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_link(url):
    """Opens a web address in the default browser.

    Raises:
        OSError: If xdg-open is missing.
    """
    tool = shutil.which("xdg-open")
    if tool is None:
        raise OSError("xdg-open not found")
    start([tool, url])
