import os
from pathlib import Path

APP_NAME = "TuxDeck"
APP_ID = "tuxdeck"
CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP_ID
CONFIG_FILE = CONFIG_DIR / "config.json"
RUNTIME_DIR = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
RESOURCES = Path(__file__).resolve().parent / "resources"
WEB_DIR = Path(__file__).resolve().parent / "web"
DEFAULT_PORT = 8790
