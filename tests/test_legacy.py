import fcntl
import os
import socket
import threading

import pytest

from rover import desktop_entry, legacy


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(legacy, "CONFIG_DIR", tmp_path / "config" / "rover")
    monkeypatch.setattr(legacy, "CONFIG_FILE", tmp_path / "config" / "rover" / "config.json")
    monkeypatch.setattr(legacy, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(legacy.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.delenv("APPIMAGE", raising=False)
    return tmp_path


def test_settings_are_copied_once(home):
    assert not legacy.take_over_config()
    old = home / "config" / "tuxdeck"
    (old / "extra").mkdir(parents=True)
    (old / "extra" / "a.json").write_text("[]")
    (old / "config.json").write_text('{"theme": "light"}')
    assert legacy.take_over_config()
    new = home / "config" / "rover"
    assert (new / "config.json").read_text() == '{"theme": "light"}' and (new / "extra" / "a.json").is_file()
    (new / "config.json").write_text("{}")
    assert not legacy.take_over_config()
    assert (new / "config.json").read_text() == "{}" and (old / "config.json").is_file()


def hold_lock(home):
    fd = os.open(home / "tuxdeck.lock", os.O_CREAT | os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def test_the_old_version_is_asked_to_quit(home):
    assert legacy.stop_old_version()
    lock = hold_lock(home)
    asked = []
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(home / f"tuxdeck-{os.getuid()}"))
        server.listen()

        def answer():
            conn, _ = server.accept()
            with conn:
                asked.append(conn.recv(100))
                conn.sendall(b"quit\n")
            os.close(lock)

        thread = threading.Thread(target=answer)
        thread.start()
        assert legacy.stop_old_version(5)
        thread.join()
    assert asked == [f"show {legacy.__version__}\n".encode()]


def test_an_old_version_that_stays_is_reported(home):
    lock = hold_lock(home)
    assert not legacy.stop_old_version(0.3)
    os.close(lock)


def test_autostart_and_menu_entry_are_replaced(home, monkeypatch):
    icon = home / "icon.png"
    icon.write_bytes(b"png")
    legacy.take_over_entries(icon)
    assert not desktop_entry.autostart_enabled()
    autostart = home / "config" / "autostart" / "tuxdeck.desktop"
    menu = home / "share" / "applications" / "tuxdeck.desktop"
    for path in (autostart, menu):
        path.parent.mkdir(parents=True)
        path.write_text("[Desktop Entry]\nX-AppImage-Version=0.1.0\n")
    monkeypatch.setenv("APPIMAGE", "/opt/New.AppImage")
    legacy.take_over_entries(icon)
    assert not autostart.exists() and not menu.exists()
    assert "/opt/New.AppImage" in desktop_entry.autostart_path().read_text()
    assert desktop_entry.is_installed("/opt/New.AppImage")
