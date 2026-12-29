from pathlib import Path

import pytest

from tuxdeck import desktop_entry


@pytest.fixture(autouse=True)
def data_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    return tmp_path


def test_render_quotes_paths_with_spaces():
    text = desktop_entry.render("/home/justin/My Apps/TuxDeck.AppImage")
    assert 'Exec="/home/justin/My Apps/TuxDeck.AppImage"' in text
    assert "Icon=tuxdeck" in text


def test_render_escapes_special_characters():
    assert desktop_entry.quote_exec('/a/"b"/$c') == '"/a/\\"b\\"/\\$c"'


def test_install_and_remove(data_home, tmp_path):
    icon = tmp_path / "icon.png"
    icon.write_bytes(b"png")
    entry = desktop_entry.install("/opt/app.AppImage", icon)
    assert entry == data_home / "applications" / "tuxdeck.desktop"
    assert Path(data_home / "icons/hicolor/256x256/apps/tuxdeck.png").read_bytes() == b"png"
    assert desktop_entry.is_installed("/opt/app.AppImage")
    assert not desktop_entry.is_installed("/other/app.AppImage")
    desktop_entry.remove()
    assert not entry.exists()
    assert not desktop_entry.is_installed("/opt/app.AppImage")


@pytest.fixture
def config_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    return tmp_path / "config"


def test_autostart_entry_starts_minimized(config_home):
    path = desktop_entry.enable_autostart(["/home/justin/Apps/TuxDeck.AppImage"])
    assert path == config_home / "autostart" / "tuxdeck.desktop"
    text = path.read_text()
    assert 'Exec="/home/justin/Apps/TuxDeck.AppImage" --minimized' in text
    assert desktop_entry.autostart_enabled()
    desktop_entry.disable_autostart()
    assert not desktop_entry.autostart_enabled()


def test_launch_command_prefers_appimage(monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/opt/TuxDeck.AppImage")
    assert desktop_entry.launch_command() == ["/opt/TuxDeck.AppImage"]
    monkeypatch.delenv("APPIMAGE")
    monkeypatch.setattr(desktop_entry.shutil, "which", lambda name: None)
    command = desktop_entry.launch_command()
    assert command[0] == "env" and command[1].startswith("PYTHONPATH=") and command[-2:] == ["-m", "tuxdeck"]


def test_refresh_autostart_follows_moved_appimage(config_home, monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/old/TuxDeck.AppImage")
    desktop_entry.enable_autostart()
    monkeypatch.setenv("APPIMAGE", "/new/TuxDeck.AppImage")
    assert desktop_entry.refresh_autostart() is True
    assert "/new/TuxDeck.AppImage" in desktop_entry.autostart_path().read_text()
    assert desktop_entry.refresh_autostart() is False


def test_retarget_moves_menu_and_autostart(tmp_path, monkeypatch):
    from tuxdeck import desktop_entry

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(desktop_entry, "_refresh", lambda: None)
    old, new = tmp_path / "TuxDeck-0.5.0.AppImage", tmp_path / "TuxDeck-0.6.0.AppImage"
    desktop_entry.entry_path().parent.mkdir(parents=True)
    desktop_entry.entry_path().write_text(desktop_entry.render(old), "utf-8")
    desktop_entry.enable_autostart([str(old)])
    desktop_entry.retarget(old, new)
    assert desktop_entry.is_installed(new)
    assert str(new) in desktop_entry.autostart_path().read_text("utf-8")
    assert str(old) not in desktop_entry.autostart_path().read_text("utf-8")
