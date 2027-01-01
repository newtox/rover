import copy
import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlsplit

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from rover.actions import Services  # noqa: E402
from rover.clients import Equinox, Meteor, Orbit, Translator  # noqa: E402
from rover.config import Deck, normalize  # noqa: E402

ORBIT = {
    "version": "0.7.0", "scene": 0, "stream": None, "recording": 75,
    "scenes": [
        {"name": "Game", "sources": [{"id": "i1", "name": "Webcam", "visible": True}]},
        {"name": "Pause", "sources": []},
    ],
    "channels": [{"id": "mic", "name": "Mic", "muted": False, "gain": -3.0}],
}
METEOR = {"version": "0.10.0", "playing": [7], "recording": False, "listen": True,
            "sounds": [{"id": 7, "title": "Bruh", "category": "Memes", "color": ""},
                       {"id": 8, "title": "Airhorn", "category": "Memes", "color": ""}]}
EQUINOX = {"ok": True, "channels": [
    {"key": "HW1", "name": "Rode", "gain": 0.0, "mute": True, "solo": False, "monitor": False, "routes": ["B1"]},
    {"key": "B1", "name": "B1", "gain": -6.0, "mute": False, "monitor": False},
]}

TRANSLATOR = {"state": "running", "running": True, "language": "ja", "speaks": "de", "output": "",
              "outputs": {"B1": "Equinox-B1 · Main Mic", "B2": "Equinox-B2"},
              "test_device": None, "remaining": 42, "error": None, "listening": True}
LANGUAGES = {"de": "Deutsch", "en": "Englisch", "ja": "Japanisch"}


class FakeProgram:
    """Listens on a socket like one of the programs and remembers what it was asked."""

    def __init__(self, path, answer):
        self.path, self.answer, self.requests = path, answer, []
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(str(path))
        self.sock.listen(8)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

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
        if self.sock.fileno() < 0:
            return
        # Closing alone doesn't wake up accept(). The thread would live on and take a connection
        # from the next test, whose socket gets the same number.
        self.sock.shutdown(socket.SHUT_RDWR)
        self.thread.join()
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
    """Orbit, Meteor and Equinox as fakes on real sockets."""
    paths = {cls: tmp_path / cls.__name__ for cls in (Orbit, Meteor, Equinox)}
    for cls, path in paths.items():
        monkeypatch.setattr(cls, "path", lambda _self, path=path: path)
    orbit = copy.deepcopy(ORBIT)
    fakes = {
        "orbit": FakeProgram(paths[Orbit], lambda r: {"ok": True, "message": "", "data": orbit}
                             if r["command"] == "state" else {"ok": True, "message": "done"}),
        "meteor": FakeProgram(paths[Meteor], lambda r: METEOR if r["cmd"] == "status" else None),
        "equinox": FakeProgram(paths[Equinox], lambda r: EQUINOX),
    }
    yield fakes
    for fake in fakes.values():
        fake.close()


@pytest.fixture
def translator(monkeypatch):
    """The translator as a fake on a real port. It refuses German, its user's own language."""
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            command, args = url.path.removeprefix("/api/"), dict(parse_qsl(url.query))
            requests.append((command, args))
            reply = {"languages": LANGUAGES, "speaks": "de"} if command == "languages" else TRANSLATOR
            refused = args.get("lang") == "de"
            body = json.dumps({"error": "own language"} if refused else reply).encode()
            self.send_response(400 if refused else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    monkeypatch.setattr(Translator, "port", server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield requests
    server.shutdown()
    server.server_close()


@pytest.fixture
def services():
    return Services(players=FakePlayers())


@pytest.fixture
def deck():
    return Deck(normalize({}), save=lambda cfg: None)
