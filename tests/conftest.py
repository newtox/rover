import copy
import json
import os
import socket
import threading

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from tuxdeck.actions import Services  # noqa: E402
from tuxdeck.clients import TuxMeeter, TuxPad, TuxStudio  # noqa: E402
from tuxdeck.config import Deck, normalize  # noqa: E402

TUXSTUDIO = {
    "version": "0.7.0", "scene": 0, "stream": None, "recording": 75,
    "scenes": [
        {"name": "Game", "sources": [{"id": "i1", "name": "Webcam", "visible": True}]},
        {"name": "Pause", "sources": []},
    ],
    "channels": [{"id": "mic", "name": "Mic", "muted": False, "gain": -3.0}],
}
TUXPAD = {"version": "0.10.0", "playing": [7], "recording": False, "listen": True,
            "sounds": [{"id": 7, "title": "Bruh", "category": "Memes", "color": ""},
                       {"id": 8, "title": "Airhorn", "category": "Memes", "color": ""}]}
TUXMEETER = {"ok": True, "channels": [
    {"key": "HW1", "name": "Rode", "gain": 0.0, "mute": True, "solo": False, "monitor": False, "routes": ["B1"]},
    {"key": "B1", "name": "B1", "gain": -6.0, "mute": False, "monitor": False},
]}


class FakeProgram:
    """Listens on a socket like one of the programs and remembers what it was asked."""

    def __init__(self, path, answer):
        self.path, self.answer, self.requests = path, answer, []
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(path))
        self.sock.listen(8)
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                data = b""
                while not data.endswith(b"\n"):
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                if not data:
                    continue
                request = json.loads(data)
                self.requests.append(request)
                reply = self.answer(request)
                if reply is not None:
                    conn.sendall(reply if isinstance(reply, bytes) else json.dumps(reply).encode() + b"\n")

    def close(self):
        self.sock.close()
        self.path.unlink(missing_ok=True)


class FakePlayers:
    def __init__(self):
        self.sent = []

    def state(self):
        return {"name": "x", "playing": True, "title": "Song"}

    def send(self, command):
        self.sent.append(command)


@pytest.fixture
def programs(tmp_path, monkeypatch):
    """TuxStudio, TuxPad and TuxMeeter as fakes on real sockets."""
    paths = {cls: tmp_path / cls.__name__ for cls in (TuxStudio, TuxPad, TuxMeeter)}
    for cls, path in paths.items():
        monkeypatch.setattr(cls, "path", lambda _self, path=path: path)
    tuxstudio = copy.deepcopy(TUXSTUDIO)
    fakes = {
        "tuxstudio": FakeProgram(paths[TuxStudio], lambda r: {"ok": True, "message": "", "data": tuxstudio}
                             if r["command"] == "state" else {"ok": True, "message": "done"}),
        "tuxpad": FakeProgram(paths[TuxPad], lambda r: TUXPAD if r["cmd"] == "status" else None),
        "tuxmeeter": FakeProgram(paths[TuxMeeter], lambda r: TUXMEETER),
    }
    yield fakes
    for fake in fakes.values():
        fake.close()


@pytest.fixture
def services():
    return Services(players=FakePlayers())


@pytest.fixture
def deck():
    return Deck(normalize({}), save=lambda cfg: None)
