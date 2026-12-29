import http.client
import json
import time

import pytest

from tuxdeck import server as server_module
from tuxdeck.hub import Hub
from tuxdeck.pairing import MAX_TRIES, Pairing
from tuxdeck.server import DeckServer, allowed_host, is_local


@pytest.fixture
def app(deck, services, programs):
    hub = Hub(deck, services)
    pairing = Pairing(deck)
    server = DeckServer(deck, hub, pairing, services)
    server.start(0, "127.0.0.1")
    hub.start()
    yield server
    server.stop()
    hub.stop()


def ask(app, method, path, data=None, cookie=None, **headers):
    conn = http.client.HTTPConnection("127.0.0.1", app.port, timeout=5)
    headers = {name.replace("_", "-"): value for name, value in headers.items()}
    if cookie:
        headers["Cookie"] = cookie
    body = None
    if data is not None:
        body = json.dumps(data)
        headers.setdefault("Content-Type", "application/json")
    conn.request(method, path, body, headers)
    response = conn.getresponse()
    raw = response.read()
    conn.close()
    return response, json.loads(raw) if response.headers["Content-Type"] == "application/json" else raw


def pair(app, name="Phone"):
    response, _ = ask(app, "POST", "/api/pair", {"pin": app.pairing.open(), "name": name})
    assert response.status == 200
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    return cookie.split(";")[0]


def test_page_and_files_are_served(app):
    for path in ("/", "/app.js", "/style.css", "/icons.json", "/icon.png", "/manifest.webmanifest"):
        response, body = ask(app, "GET", path)
        assert response.status == 200 and body, path
        assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert ask(app, "GET", "/../config.json")[0].status == 404


def test_nothing_works_without_pairing(app):
    assert ask(app, "GET", "/api/hello")[1]["paired"] is False
    for method, path in (("GET", "/api/events"), ("GET", "/api/catalog"), ("GET", "/api/choices?type=tuxstudio.scene"),
                         ("POST", "/api/press"), ("POST", "/api/button"), ("POST", "/api/page/add")):
        response, _ = ask(app, method, path, {} if method == "POST" else None, cookie="tuxdeck=abc.def")
        assert response.status == 401, path


def test_pairing_needs_the_pin_and_works_once(app, deck):
    assert ask(app, "POST", "/api/pair", {"pin": ""})[1] == {"error": "closed"}
    pin = app.pairing.open()
    wrong = "000000" if pin != "000000" else "111111"
    assert ask(app, "POST", "/api/pair", {"pin": wrong})[1] == {"error": "wrong"}
    assert ask(app, "POST", "/api/pair", {"pin": pin, "name": "S23+"})[0].status == 200
    assert ask(app, "POST", "/api/pair", {"pin": pin})[1] == {"error": "closed"}
    assert deck.cfg["devices"][0]["name"] == "S23+"


def test_guessing_the_pin_is_stopped(app):
    pin = app.pairing.open()
    answers = [ask(app, "POST", "/api/pair", {"pin": "x"})[1]["error"] for _ in range(MAX_TRIES)]
    assert answers == ["wrong"] * (MAX_TRIES - 1) + ["locked"]
    assert ask(app, "POST", "/api/pair", {"pin": pin})[1] == {"error": "locked"}


def test_the_config_has_no_usable_token(app, deck):
    secret = pair(app).split("=", 1)[1].split(".", 1)[1]
    assert secret not in json.dumps(deck.cfg)


def test_other_websites_are_refused(app):
    cookie = pair(app)
    assert ask(app, "GET", "/api/catalog", cookie=cookie, Host="evil.example")[0].status == 403
    assert ask(app, "POST", "/api/press", {"id": "x"}, cookie, Origin="http://evil.example")[0].status == 403
    # What a plain form on another website could send.
    assert ask(app, "POST", "/api/press", {"id": "x"}, cookie, Content_Type="text/plain")[0].status == 400


@pytest.mark.parametrize("address, local", [("192.168.178.20", True), ("127.0.0.1", True), ("10.1.2.3", True),
                                            ("8.8.8.8", False), ("nonsense", False)])
def test_only_the_home_network_is_allowed(address, local):
    assert is_local(address) is local


def test_hosts(monkeypatch):
    monkeypatch.setattr(server_module.socket, "gethostname", lambda: "BIG-NEW-ORANGE-NOBARA")
    assert allowed_host("192.168.178.20:8790") and allowed_host("localhost:8790")
    assert allowed_host("big-new-orange-nobara.local:8790")
    assert not allowed_host("evil.example:8790") and not allowed_host(None)


def test_press(app, deck, programs):
    cookie = pair(app)
    page = deck.pages()[0]
    ask(app, "POST", "/api/button", {"page": page["id"], "slot": 20, "button": {
        "action": {"type": "tuxstudio.scene", "scene": "Pause", "title": "Pause"}}}, cookie)
    button = deck.pages()[0]["buttons"][20]
    response, _ = ask(app, "POST", "/api/press", {"id": button["id"]}, cookie)
    assert response.status == 200
    assert {"command": "scene", "args": {"scene": "Pause"}} in programs["tuxstudio"].requests
    response, answer = ask(app, "POST", "/api/press", {"id": "gone"}, cookie)
    assert response.status == 409 and answer["error"]


def test_editing(app, deck):
    cookie = pair(app)
    page = deck.pages()[0]["id"]
    response, answer = ask(app, "POST", "/api/button", {"page": page, "slot": 0, "button": {
        "action": {"type": "link", "url": "file:///etc"}}}, cookie)
    assert response.status == 409 and "http" in answer["error"]
    assert ask(app, "POST", "/api/button", {"page": page, "slot": "0", "button": None}, cookie)[0].status == 409
    assert ask(app, "POST", "/api/button", {"page": page, "slot": 0, "button": None}, cookie)[0].status == 200
    assert deck.pages()[0]["buttons"][0] is None
    new = ask(app, "POST", "/api/page/add", {"name": "Game"}, cookie)[1]["id"]
    assert ask(app, "POST", "/api/page/rename", {"page": new, "name": "Stream"}, cookie)[0].status == 200
    assert deck.pages()[1]["name"] == "Stream"
    assert ask(app, "POST", "/api/page/delete", {"page": new}, cookie)[0].status == 200
    assert ask(app, "POST", "/api/nope", {}, cookie)[0].status == 404


def test_read_only_devices_can_only_press(app, deck):
    cookie = pair(app)
    app.pairing.set_edit(deck.cfg["devices"][0]["id"], False)
    page = deck.pages()[0]
    assert ask(app, "POST", "/api/swap", {"page": page["id"], "from": 0, "to": 1}, cookie)[0].status == 403
    assert ask(app, "POST", "/api/press", {"id": page["buttons"][3]["id"]}, cookie)[0].status == 200


def read_event(response):
    kind = response.fp.readline().decode().removeprefix("event: ").strip()
    data = json.loads(response.fp.readline().decode().removeprefix("data: "))
    response.fp.readline()
    return kind, data


def test_devices_follow_changes_until_they_are_removed(app, deck, programs):
    cookie = pair(app)
    conn = http.client.HTTPConnection("127.0.0.1", app.port, timeout=5)
    conn.request("GET", "/api/events", headers={"Cookie": cookie})
    response = conn.getresponse()
    kind, data = read_event(response)
    assert kind == "deck" and data["rows"] == 3 and data["edit"] is True
    assert data["pages"][0]["buttons"][0]["auto_label"] == "Stream"
    kind, states = read_event(response)
    assert kind == "states" and {"on": True, "text": "1:15"} in states.values()
    assert app.connected() == {deck.cfg["devices"][0]["id"]}
    deck.set_shape(2, 4)
    while kind != "deck":
        kind, data = read_event(response)
    assert data["columns"] == 4
    app.pairing.remove(deck.cfg["devices"][0]["id"])
    while kind != "bye":
        kind, _ = read_event(response)
    deadline = time.monotonic() + 3
    while app.connected() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not app.connected() and app.hub.watchers == 0
    assert ask(app, "GET", "/api/catalog", cookie=cookie)[0].status == 401


def test_broken_requests(app):
    cookie = pair(app)
    for body in (b"", b"{", b"[1]"):
        conn = http.client.HTTPConnection("127.0.0.1", app.port, timeout=5)
        conn.request("POST", "/api/press", body, {"Cookie": cookie, "Content-Type": "application/json"})
        assert conn.getresponse().status == 400
        conn.close()
