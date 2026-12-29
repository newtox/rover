import hashlib
import hmac
import secrets
import threading
import time
from datetime import date

from .config import MAX_LABEL, clean_device, new_id

MAX_TRIES = 5
LOCK_SECONDS = 60
MAX_DEVICES = 20


def hashed(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


class Pairing:
    """Which devices may use the deck. A new one needs the PIN, which only exists while the window shows it.
    The config stores only the hash of a device's secret.
    """

    def __init__(self, deck):
        self.deck = deck
        self.lock = threading.Lock()
        self.pin = ""
        self.tries = 0
        self.locked_until = 0.0

    def open(self):
        """Allows pairing and returns a new PIN."""
        with self.lock:
            self.pin = f"{secrets.randbelow(10**6):06d}"
            self.tries = 0
            return self.pin

    def close(self):
        """Ends pairing, the PIN stops working."""
        with self.lock:
            self.pin = ""

    def pair(self, pin, name):
        """Adds a device if the PIN is right. The PIN works once. After too many wrong ones, pairing is
        locked for a minute and the PIN is gone.

        Returns:
            The device's token for its cookie and an empty string, or None and an error code:
            "closed", "locked" or "wrong".
        """
        with self.lock:
            if time.monotonic() < self.locked_until:
                return None, "locked"
            if not self.pin:
                return None, "closed"
            if not hmac.compare_digest(self.pin.encode(), str(pin).strip().encode()):
                self.tries += 1
                if self.tries >= MAX_TRIES:
                    self.pin = ""
                    self.locked_until = time.monotonic() + LOCK_SECONDS
                    return None, "locked"
                return None, "wrong"
            self.pin = ""
        secret = secrets.token_urlsafe(32)
        device = clean_device({"id": new_id(), "token": hashed(secret), "name": str(name).strip()[:MAX_LABEL],
                               "added": date.today().isoformat()})
        with self.deck.lock:
            devices = self.deck.cfg["devices"]
            devices.append(device)
            del devices[:-MAX_DEVICES]
        self.deck.changed()
        return f"{device['id']}.{secret}", ""

    def device(self, token):
        """A copy of the device this token belongs to, or None."""
        device_id, _, secret = str(token or "").partition(".")
        with self.deck.lock:
            for device in self.deck.cfg["devices"]:
                if device["id"] == device_id and hmac.compare_digest(device["token"], hashed(secret)):
                    return dict(device)
        return None

    def device_by_id(self, device_id):
        """A copy of the device, or None if it was removed."""
        with self.deck.lock:
            return next((dict(d) for d in self.deck.cfg["devices"] if d["id"] == device_id), None)

    def remove(self, device_id):
        """Takes a device's access away."""
        with self.deck.lock:
            self.deck.cfg["devices"][:] = [d for d in self.deck.cfg["devices"] if d["id"] != device_id]
        self.deck.changed()

    def set_edit(self, device_id, on):
        """Allows a device to change the deck, or only to press buttons."""
        with self.deck.lock:
            for device in self.deck.cfg["devices"]:
                if device["id"] == device_id:
                    device["edit"] = bool(on)
        self.deck.changed()
