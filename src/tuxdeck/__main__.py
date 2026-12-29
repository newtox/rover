import argparse
import sys

from . import __version__
from .config import load_config
from .constants import APP_ID, APP_NAME
from .i18n import set_language, tr


def build_parser():
    parser = argparse.ArgumentParser(prog=APP_ID,
                                     description=tr("Turns your phone into a stream deck for your Linux PC."))
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--minimized", action="store_true",
                        help=tr("start hidden in the system tray, e.g. when starting at login"))
    return parser


def main():
    set_language(load_config()["language"])
    build_parser().parse_known_args()
    try:
        from .app import run
    except ImportError as e:
        print(tr("Missing dependency: {error}\n\nSee the README for installation.", error=e), file=sys.stderr)
        return 1
    return run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
