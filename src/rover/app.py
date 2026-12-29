import fcntl
import os
import signal
import subprocess
import sys
import time

from PySide6 import QtCore, QtNetwork, QtWidgets

from . import __version__, desktop_entry, legacy, updater
from .actions import Services
from .config import Deck, load_config, save_config
from .constants import APP_ID, APP_NAME, RUNTIME_DIR
from .hub import Hub
from .i18n import set_language, tr
from .pairing import Pairing
from .server import DeckServer
from .ui.style import apply_theme
from .ui.tray import Tray
from .ui.window import ICON_PATH, MainWindow

SERVER_NAME = f"{APP_ID}-{os.getuid()}"


def acquire_lock():
    """Takes the lock that allows only one Rover per user.
    Returns the lock's file descriptor, or None if another instance holds it.
    """
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(RUNTIME_DIR / f"{APP_ID}.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def wait_for_lock(seconds=15.0):
    """Waits until the old instance has quit and released the lock. None if it takes too long."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        lock = acquire_lock()
        if lock is not None:
            return lock
        time.sleep(0.2)
    return None


def contact_running_instance():
    """Asks the running instance to show its window, and tells it our version.

    Returns:
        "quit" if it's older and quits so this one can take over, "shown" if it showed its window,
        or None if it can't be reached.
    """
    sock = QtNetwork.QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(500):
        return None
    sock.write(f"show {__version__}\n".encode())
    sock.waitForBytesWritten(500)
    reply = bytes(sock.readAll()) if sock.waitForReadyRead(1500) else b""
    sock.disconnectFromServer()
    return "quit" if reply.startswith(b"quit") else "shown"


def listen_for_instances(win):
    """Listens on a local socket for instances started later. Shows the window for them,
    or quits if they're newer, see contact_running_instance().
    """
    QtNetwork.QLocalServer.removeServer(SERVER_NAME)
    server = QtNetwork.QLocalServer(win)

    def on_message(conn):
        newer = updater.hand_over(bytes(conn.readAll()))
        conn.write(b"quit\n" if newer else b"shown\n")
        conn.flush()
        if newer:
            QtCore.QTimer.singleShot(300, QtWidgets.QApplication.quit)
        else:
            win.show_window()

    def on_connection():
        while server.hasPendingConnections():
            conn = server.nextPendingConnection()
            conn.readyRead.connect(lambda c=conn: on_message(c))
            conn.disconnected.connect(conn.deleteLater)

    server.newConnection.connect(on_connection)
    server.listen(SERVER_NAME)
    return server


def restart_command(win, argv):
    """The command and environment to start Rover again, e.g. after an update."""
    args = [arg for arg in argv[1:] if arg != "--minimized"]
    appimage = win.update_path or os.environ.get("APPIMAGE")
    command = [appimage, *args] if appimage else [sys.executable, "-m", APP_ID, *args]
    return command, updater.clean_environment(os.environ)


def start_after_exit(command, env):
    """Starts the command once this process has exited, through a small shell loop."""
    script = 'while kill -0 "$0" 2>/dev/null; do sleep 0.2; done; exec "$@"'
    subprocess.Popen(["sh", "-c", script, str(os.getpid()), *command], env=env, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run(argv):
    """Starts the app: makes sure only one instance runs, starts the server for the devices and shows
    the window, or only the tray icon with --minimized. Returns the exit code.
    """
    app = QtWidgets.QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setApplicationVersion(__version__)
    if not legacy.stop_old_version():
        QtWidgets.QMessageBox.critical(None, APP_NAME, tr("{app} is already running.", app=legacy.OLD_NAME))
        return 1
    if legacy.take_over_config():
        set_language(load_config()["language"])
    lock = acquire_lock()
    if lock is None:
        answer = contact_running_instance()
        if answer == "shown":
            return 0
        lock = wait_for_lock() if answer == "quit" else None
        if lock is None:
            QtWidgets.QMessageBox.critical(None, APP_NAME, tr("{app} is already running.", app=APP_NAME))
            return 1
    cfg = load_config()
    apply_theme(app, cfg["theme"], cfg["accent"])
    services = Services()
    deck = Deck(cfg)
    hub = Hub(deck, services)
    pairing = Pairing(deck)
    server = DeckServer(deck, hub, pairing, services)
    error = ""
    try:
        server.start(cfg["port"])
    except OSError as e:
        error = e.strerror or str(e)
    hub.start()

    win = MainWindow(cfg, deck, hub, server, pairing, services, error)
    if QtWidgets.QSystemTrayIcon.isSystemTrayAvailable():
        win.tray = Tray(win)
        win.tray.show()
    app.setQuitOnLastWindowClosed(win.tray is None)
    instances = listen_for_instances(win)
    legacy.take_over_entries(ICON_PATH)
    desktop_entry.refresh_autostart()
    if win.tray is None or "--minimized" not in argv:
        win.show()
        QtCore.QTimer.singleShot(0, win.offer_app_menu)
    if error:
        QtCore.QTimer.singleShot(0, win.show_window)
        QtCore.QTimer.singleShot(200, win.change_port)

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: app.quit())
    # Python only runs signal handlers when it gets a turn, which Qt's event loop doesn't give it by itself.
    wake = QtCore.QTimer()
    wake.timeout.connect(lambda: None)
    wake.start(300)

    try:
        return app.exec()
    finally:
        save_config(cfg)
        if win.restart_requested:
            start_after_exit(*restart_command(win, argv))
        hub.stop()
        server.stop()
        services.keyboard.close()
        instances.close()
        os.close(lock)
