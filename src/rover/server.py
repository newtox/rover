import ipaddress
import json
import mimetypes
import queue
import re
import socket
import threading
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import __version__, actions
from .accents import ACCENTS
from .config import DeckError
from .constants import RESOURCES, WEB_DIR
from .i18n import current_language, tr
from .web_texts import web_texts

# Keeps the name from before the program was renamed, so paired devices stay signed in.
COOKIE = "tuxdeck"
COOKIE_DAYS = 400
MAX_BODY = 32 * 1024
MAX_STREAMS = 24
HEARTBEAT = 10.0
FILES = {
    "/": WEB_DIR / "index.html",
    **{f"/{name}": WEB_DIR / name for name in ("app.js", "style.css", "manifest.webmanifest")},
    "/icons.json": RESOURCES / "icons.json",
    "/icon.png": RESOURCES / "icon.png",
}
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; "
                               "base-uri 'none'; form-action 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def local_address():
    """This PC's address in the home network, or 127.0.0.1 without one."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            # Connecting UDP sends nothing, it only picks the network the PC would use.
            sock.connect(("192.0.2.1", 9))
            return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def is_local(address):
    """Whether the address is in a private network. Requests from the internet are refused, even if the
    router forwards the port.
    """
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip in ipaddress.ip_network("100.64.0.0/10")


def allowed_host(header):
    """Whether the page was opened under an address of this PC. Any other name could be a website that
    points its domain here to get at the deck.
    """
    host = re.sub(r":\d+$", "", header or "").strip("[]").casefold()
    name = socket.gethostname().casefold().split(".")[0]
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return host in ("localhost", name, f"{name}.local", f"{name}.lan", f"{name}.fritz.box", f"{name}.home")


class Handler(BaseHTTPRequestHandler):
    server_version = "Rover"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 20

    def log_message(self, *_args):
        pass

    @property
    def app(self):
        return self.server.app

    def send(self, status, body=b"", kind="application/json", headers=None):
        self.send_response(status)
        for name, value in {**HEADERS, "Content-Type": kind, "Content-Length": str(len(body)),
                            "Cache-Control": "no-store", **(headers or {})}.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def reply(self, data, status=200, headers=None):
        self.send(status, json.dumps(data, ensure_ascii=False).encode(), headers=headers)

    def error(self, status, message=""):
        # The rest of the request may not have been read, so the connection can't be used again.
        self.close_connection = True
        self.reply({"error": message}, status)

    def device(self):
        """The paired device that sent the request, or None."""
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except CookieError:
            return None
        return self.app.pairing.device(cookie.value) if cookie else None

    def guard(self):
        """Refuses requests from outside the home network and from other websites. Returns whether it's fine."""
        origin = self.headers.get("Origin")
        same = origin is None or urlsplit(origin).netloc == self.headers.get("Host")
        if is_local(self.client_address[0]) and allowed_host(self.headers.get("Host")) and same:
            return True
        self.error(403, "forbidden")
        return False

    def do_GET(self):
        if not self.guard():
            return
        url = urlsplit(self.path)
        if url.path in FILES:
            path = FILES[url.path]
            kind = "application/manifest+json" if path.suffix == ".webmanifest" else mimetypes.guess_type(path)[0]
            self.send(200, path.read_bytes(), kind or "application/octet-stream", {"Cache-Control": "no-cache"})
            return
        device = self.device()
        if url.path == "/api/hello":
            self.reply({"paired": device is not None, "language": current_language(), "texts": web_texts(),
                        "look": self.app.style(), "version": __version__})
        elif not url.path.startswith("/api/"):
            self.error(404, "not found")
        elif device is None:
            self.error(401, "not paired")
        elif url.path == "/api/events":
            self.stream(device)
        elif url.path == "/api/catalog":
            self.reply(actions.catalog())
        elif url.path == "/api/choices":
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            self.reply(actions.choices(self.app.services, query.get("type"), query.get("field")))
        else:
            self.error(404, "not found")

    do_HEAD = do_GET

    def body(self):
        """The request's JSON object, or None if it isn't one."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        # Forms on other websites can't send this type without asking first.
        if not 0 < length <= MAX_BODY or not self.headers.get("Content-Type", "").startswith("application/json"):
            return None
        try:
            data = json.loads(self.rfile.read(length))
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    def do_POST(self):
        if not self.guard():
            return
        data = self.body()
        if data is None:
            self.error(400, "bad request")
            return
        if self.path == "/api/pair":
            self.pair(data)
            return
        device = self.device()
        if device is None:
            self.error(401, "not paired")
            return
        if self.path != "/api/press" and not device["edit"]:
            self.error(403, "read only")
            return
        try:
            result = self.edit(data) if self.path != "/api/press" else self.app.hub.press(str(data.get("id")))
        except DeckError as e:
            self.reply({"error": str(e)}, 409)
        except LookupError:
            self.error(404, "not found")
        else:
            self.reply(result or {})

    def pair(self, data):
        token, error = self.app.pairing.pair(data.get("pin", ""), data.get("name") or "")
        if error:
            self.reply({"error": error}, 403)
            return
        cookie = f"{COOKIE}={token}; Max-Age={COOKIE_DAYS * 86400}; Path=/; HttpOnly; SameSite=Strict"
        self.reply({}, headers={"Set-Cookie": cookie})

    def edit(self, data):
        """Changes the deck.

        Raises:
            DeckError: If the change isn't possible.
            LookupError: If the address doesn't exist.
        """
        deck = self.app.deck
        page = str(data.get("page", ""))
        if self.path == "/api/button":
            button = data.get("button")
            if button is not None:
                if not isinstance(button, dict) or not isinstance(button.get("action"), dict):
                    raise DeckError(tr("This isn't a button."))
                button = {**button, "action": actions.check(button["action"])}
            deck.set_button(page, data.get("slot"), button)
        elif self.path == "/api/swap":
            deck.swap(page, data.get("from"), data.get("to"))
        elif self.path == "/api/page/add":
            return {"id": deck.add_page(data.get("name", ""))}
        elif self.path == "/api/page/rename":
            deck.rename_page(page, data.get("name", ""))
        elif self.path == "/api/page/delete":
            deck.delete_page(page)
        else:
            raise LookupError(self.path)
        return None

    def stream(self, device):
        """Sends the deck, and after that every change, as server-sent events until the device leaves."""
        events = self.app.subscribe(device["id"])
        if events is None:
            self.error(503, "too many devices")
            return
        try:
            self.close_connection = True
            self.send_response(200)
            for name, value in {**HEADERS, "Content-Type": "text/event-stream", "Cache-Control": "no-store",
                                "Connection": "close"}.items():
                self.send_header(name, value)
            self.end_headers()
            while True:
                kind = events.get(timeout=HEARTBEAT)
                if kind == "stop":
                    return
                current = self.app.pairing.device_by_id(device["id"])
                if current is None:
                    self.wfile.write(b"event: bye\ndata: {}\n\n")
                    return
                data = self.app.deck_data(current) if kind == "deck" else self.app.hub.states
                self.wfile.write(f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode())
                self.wfile.flush()
        except OSError:
            pass
        finally:
            self.app.unsubscribe(events)


class DeckServer:
    """The web server for the devices, and who is connected right now."""

    def __init__(self, deck, hub, pairing, services):
        self.deck = deck
        self.hub = hub
        self.pairing = pairing
        self.services = services
        self.http = None
        self.streams = {}
        self.lock = threading.Lock()
        self.on_streams = lambda: None
        deck.listeners.append(lambda: self.publish("deck"))
        hub.listeners.append(lambda: self.publish("states"))

    def start(self, port, host=""):
        """Starts the server in the background.

        Raises:
            OSError: If the port is taken.
        """
        self.http = ThreadingHTTPServer((host, port), Handler, bind_and_activate=False)
        self.http.daemon_threads = True
        self.http.app = self
        try:
            self.http.server_bind()
            self.http.server_activate()
        except OSError:
            self.http.server_close()
            self.http = None
            raise
        threading.Thread(target=self.http.serve_forever, name="rover-server", daemon=True).start()

    def stop(self):
        """Stops the server and disconnects all devices."""
        if self.http is None:
            return
        self.publish("stop")
        self.http.shutdown()
        self.http.server_close()
        self.http = None

    @property
    def port(self):
        return self.http.server_address[1] if self.http else 0

    def deck_data(self, device):
        """Everything a device needs to draw the deck."""
        pages = self.deck.pages()
        rows, columns = self.deck.cfg["shape"]
        for page in pages:
            page["buttons"] = [button and {**button, **self.look(button)} for button in page["buttons"]]
        return {"pages": pages, "rows": rows, "columns": columns, "edit": device["edit"], "states": self.hub.states,
                "look": self.style()}

    def style(self):
        """The theme and the accent colors, for the page on the device."""
        cfg = self.deck.cfg
        return {"theme": cfg["theme"], "accents": ACCENTS[cfg["accent"]]}

    @staticmethod
    def look(button):
        """What the button shows if the user didn't set it, and whether holding it down repeats it."""
        kind = actions.ACTIONS.get(button["action"]["type"])
        return {"auto_label": actions.describe(button["action"]), "auto_icon": kind.icon if kind else "app",
                "repeat": bool(kind and kind.repeat)}

    def subscribe(self, device_id):
        """A queue of events for a device, starting with the whole deck. None if too many are connected."""
        with self.lock:
            if len(self.streams) >= MAX_STREAMS:
                return None
            events = EventQueue()
            events.put("deck")
            self.streams[events] = device_id
        self.hub.watch(True)
        self.on_streams()
        return events

    def unsubscribe(self, events):
        with self.lock:
            self.streams.pop(events, None)
        self.hub.watch(False)
        self.on_streams()

    def publish(self, kind):
        with self.lock:
            streams = list(self.streams)
        for events in streams:
            events.put(kind)

    def connected(self):
        """The IDs of the devices that have the deck open."""
        with self.lock:
            return set(self.streams.values())


class EventQueue:
    """Events waiting to be sent. The same kind waits only once, because it always sends the latest state."""

    def __init__(self):
        self.queue = queue.Queue()
        self.waiting = set()
        self.lock = threading.Lock()

    def put(self, kind):
        with self.lock:
            if kind in self.waiting:
                return
            self.waiting.add(kind)
        self.queue.put(kind)

    def get(self, timeout):
        """The next event. Sends the states again after the timeout, so a lost connection is noticed."""
        try:
            kind = self.queue.get(timeout=timeout)
        except queue.Empty:
            return "states"
        with self.lock:
            self.waiting.discard(kind)
        return kind
