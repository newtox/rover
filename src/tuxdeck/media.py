import os
import subprocess
import threading

from jeepney import DBusAddress, MessageType, new_method_call
from jeepney.io.blocking import open_dbus_connection

PREFIX = "org.mpris.MediaPlayer2."
PLAYER = "org.mpris.MediaPlayer2.Player"
TIMEOUT = 2.0
COMMANDS = {"play": "PlayPause", "next": "Next", "previous": "Previous"}


class MediaError(Exception):
    pass


class Players:
    """The media players that can be controlled over MPRIS, e.g. Spotify, browsers and VLC."""

    def __init__(self, connect=open_dbus_connection):
        self.connect = connect
        self.connection = None
        self.lock = threading.Lock()
        self.last = ""

    def _call(self, address, method, signature=None, body=()):
        """Calls a D-Bus method and returns the answer's values. Reconnects next time if the bus is gone.

        Raises:
            MediaError: If the bus can't be reached or the player answers with an error.
        """
        try:
            if self.connection is None:
                self.connection = self.connect(bus="SESSION")
            reply = self.connection.send_and_get_reply(new_method_call(address, method, signature, body),
                                                       timeout=TIMEOUT)
        except Exception as e:
            if self.connection is not None:
                self.connection.close()
                self.connection = None
            raise MediaError(str(e)) from e
        if reply.header.message_type is MessageType.error:
            raise MediaError(str(reply.body[0]) if reply.body else "player error")
        return reply.body

    def _properties(self, name):
        """Status and title of a player."""
        address = DBusAddress("/org/mpris/MediaPlayer2", bus_name=name, interface="org.freedesktop.DBus.Properties")
        values = {key: value for key, (_type, value) in self._call(address, "GetAll", "s", (PLAYER,))[0].items()}
        metadata = {key: value for key, (_type, value) in (values.get("Metadata") or {}).items()}
        artists = metadata.get("xesam:artist") or []
        artist = artists if isinstance(artists, str) else ", ".join(map(str, artists))
        title = str(metadata.get("xesam:title") or "")
        return {"name": name, "playing": values.get("PlaybackStatus") == "Playing",
                "title": f"{artist} – {title}" if artist and title else title}

    def _current(self):
        """The player to control: the one that plays, otherwise the one that played last.
        None if no player is open.
        """
        bus = DBusAddress("/org/freedesktop/DBus", bus_name="org.freedesktop.DBus", interface="org.freedesktop.DBus")
        players = []
        # playerctld only mirrors the other players.
        for name in self._call(bus, "ListNames")[0]:
            if name.startswith(PREFIX) and name != PREFIX + "playerctld":
                try:
                    players.append(self._properties(name))
                except MediaError:
                    continue
        if not players:
            return None
        player = max(players, key=lambda p: (p["playing"], p["name"] == self.last, bool(p["title"])))
        if player["playing"]:
            self.last = player["name"]
        return player

    def state(self):
        """Whether something plays and its title, or None if no player is open."""
        with self.lock:
            try:
                return self._current()
            except MediaError:
                return None

    def send(self, command):
        """Runs play, next or previous on the current player.

        Raises:
            MediaError: If no player is open or it doesn't answer.
        """
        with self.lock:
            player = self._current()
            if player is None:
                raise MediaError("no player")
            self._call(DBusAddress("/org/mpris/MediaPlayer2", bus_name=player["name"], interface=PLAYER),
                       COMMANDS[command])
            self.last = player["name"]


def pactl(*args):
    """Runs pactl and returns its output.

    Raises:
        MediaError: If pactl is missing or fails.
    """
    try:
        # The answers are parsed, so they have to be in English.
        r = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=5,
                           env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.SubprocessError) as e:
        raise MediaError(str(e)) from e
    if r.returncode != 0:
        raise MediaError(r.stderr.strip() or "pactl failed")
    return r.stdout


def muted(kind):
    """Whether the default sink or source is muted, or None if it can't be read."""
    try:
        return pactl(f"get-{kind}-mute", f"@DEFAULT_{kind.upper()}@").strip().endswith("yes")
    except MediaError:
        return None


def volume():
    """The default output's volume in percent, or None if it can't be read."""
    try:
        parts = pactl("get-sink-volume", "@DEFAULT_SINK@").split()
    except MediaError:
        return None
    return next((int(part[:-1]) for part in parts if part.endswith("%") and part[:-1].isdigit()), None)


def change_volume(step):
    """Turns the default output up or down by step percent. Never above 100 %, pactl itself would allow more."""
    current = volume()
    if current is None:
        raise MediaError("no output")
    pactl("set-sink-volume", "@DEFAULT_SINK@", f"{max(0, min(max(100, current), current + step))}%")


def toggle_mute(kind):
    pactl(f"set-{kind}-mute", f"@DEFAULT_{kind.upper()}@", "toggle")
