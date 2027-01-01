import threading
import time

from . import actions, media
from .clients import NotRunning, Refused, TooOld
from .config import DeckError
from .i18n import tr

INTERVAL = 1.0
# A program that hangs shouldn't hold up all the others every second.
SLOW_PAUSE = 10.0


class Hub:
    """Runs the buttons' actions and keeps track of what they show, e.g. the current scene.
    It only asks the programs that a button needs, and only while somebody is looking.
    """

    def __init__(self, deck, services):
        self.deck = deck
        self.services = services
        self.watchers = 0
        self.data = {}
        self.states = {}
        self.listeners = []
        self.lock = threading.Lock()
        self.refresh_lock = threading.Lock()
        self.wake = threading.Event()
        self.stopped = threading.Event()
        self.paused = {}
        self.thread = threading.Thread(target=self._loop, name="rover-hub", daemon=True)
        deck.listeners.append(self.wake.set)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopped.set()
        self.wake.set()

    def watch(self, on):
        """Counts who is looking at the deck. The first one gets fresh states right away."""
        with self.lock:
            self.watchers += 1 if on else -1
        self.wake.set()

    def _loop(self):
        while not self.stopped.is_set():
            if self.watchers > 0:
                self.refresh()
                self.wake.wait(INTERVAL)
            else:
                self.wake.wait()
            self.wake.clear()

    def _marker(self, app):
        """Something that changes when the program is restarted: its socket file."""
        try:
            stat = getattr(self.services, app).path().stat()
            return stat.st_ino, stat.st_mtime_ns
        except OSError:
            return None

    def _ask(self, app):
        """The state of one of the three programs, or None. A version that's too old is asked only once per
        start, because an old Equinox opens its window for every request it doesn't know.
        """
        marker = self._marker(app)
        if marker is None:
            return None
        until, seen = self.paused.get(app, (0, None))
        if seen == marker and time.monotonic() < until:
            return None
        started = time.monotonic()
        try:
            return getattr(self.services, app).state()
        except TooOld:
            self.paused[app] = (float("inf"), marker)
        except NotRunning:
            if time.monotonic() - started > 1:
                self.paused[app] = (time.monotonic() + SLOW_PAUSE, marker)
        return None

    def _collect(self, source):
        if source == "media":
            return self.services.players.state()
        if source == "volume":
            return media.volume()
        if source in ("output", "input"):
            return media.muted("sink" if source == "output" else "source")
        if source == "translator":
            try:
                return self.services.translator.state()
            except (NotRunning, Refused):
                return None
        return self._ask(source)

    def state(self, button):
        """What the button shows: on, text, and missing if it can't do anything right now."""
        kind = actions.ACTIONS.get(button["action"]["type"])
        if kind is None:
            return {"missing": True}
        if any(self.data.get(source) is None for source in kind.sources):
            return {"missing": True}
        try:
            return kind.state(self.data, button["action"])
        except (KeyError, IndexError, TypeError, ValueError):
            return {"missing": True}

    def refresh(self):
        """Asks the programs and tells the listeners if a button changed."""
        with self.refresh_lock:
            buttons = [button for page in self.deck.pages() for button in page["buttons"] if button]
            kinds = [actions.ACTIONS.get(button["action"]["type"]) for button in buttons]
            sources = sorted({source for kind in kinds if kind for source in kind.sources})
            self.data = {source: self._collect(source) for source in sources}
            states = {button["id"]: self.state(button) for button in buttons}
            changed = states != self.states
            self.states = states
        if changed:
            for listener in list(self.listeners):
                listener()

    def press(self, button_id):
        """Runs a button's action and refreshes the states soon.

        Raises:
            DeckError: If the button is gone or its action fails.
        """
        button = self.deck.button(button_id)
        if button is None:
            raise DeckError(tr("This button doesn't exist any more."))
        try:
            actions.run(self.services, button["action"])
        finally:
            self.wake.set()
