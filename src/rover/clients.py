import http.client
import json
import os
import socket
from pathlib import Path
from urllib.parse import urlencode

TIMEOUT = 2.0
# Orbit answers from its emergency control after 1.5 s if its window hangs, and closing a recording
# can take longer.
ORBIT_TIMEOUT = 12.0
TRANSLATOR_PORT = 8765


class NotRunning(Exception):
    """The program isn't running, or it's a version that can't be controlled yet."""


class TooOld(NotRunning):
    """The program runs, but its version doesn't know our requests."""


class Refused(Exception):
    """The program answered with an error. The message is shown as it is."""


def exchange(path, payload, answer=True, timeout=TIMEOUT):
    """Sends one line of JSON to a program's local socket and reads one line back.

    Args:
        path: The socket.
        payload: The request.
        answer: False for commands that aren't answered.
        timeout: Seconds to wait for each step.

    Raises:
        NotRunning: If nobody listens or nothing comes back.
        TooOld: If something else than JSON comes back.
    """
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(str(path))
            sock.sendall(json.dumps(payload).encode() + b"\n")
            if not answer:
                return None
            data = b""
            while not data.endswith(b"\n"):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data += chunk
    except OSError as e:
        raise NotRunning(str(e)) from e
    try:
        reply = json.loads(data)
    except ValueError as e:
        raise TooOld("unexpected answer") from e
    if not isinstance(reply, dict):
        raise TooOld("unexpected answer")
    return reply


def runtime_socket(name, fallback):
    """The path of a socket in the runtime folder, or the program's fallback in /tmp without one."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return Path(runtime, name) if runtime and os.path.isdir(runtime) else Path("/tmp", fallback)


def qt_socket(name):
    """Where Qt puts a local socket with this name: in the temporary folder."""
    return Path(os.environ.get("TMPDIR") or "/tmp") / name


class Orbit:
    def path(self):
        return runtime_socket("orbit-control.sock", f"orbit-control-{os.getuid()}.sock")

    def send(self, command, **args):
        """Runs a orbit ctl command and returns its data, if it has some.

        Raises:
            NotRunning: If Orbit isn't running.
            Refused: If Orbit rejects the command.
        """
        reply = exchange(self.path(), {"command": command, "args": args}, timeout=ORBIT_TIMEOUT)
        if not reply.get("ok"):
            raise Refused(str(reply.get("message") or ""))
        return reply.get("data") or {}

    def state(self):
        """Orbit's scenes, sources, audio channels, stream and recording.

        Raises:
            NotRunning: If Orbit isn't running or is older than 0.9.0.
        """
        try:
            return self.send("state")
        except Refused as e:
            raise TooOld(str(e)) from e


class Meteor:
    def path(self):
        return qt_socket(f"meteor-{os.getuid()}")

    def send(self, command, **args):
        exchange(self.path(), {"cmd": command, **args}, answer=False)

    def state(self, sounds=False):
        """What Meteor plays, whether it records, and the sound list if asked for.

        Raises:
            NotRunning: If Meteor isn't running or is older than 0.12.0, which doesn't answer.
        """
        return exchange(self.path(), {"cmd": "status", "sounds": sounds})


class Equinox:
    def path(self):
        return qt_socket(f"equinox-{os.getuid()}")

    def send(self, command, **args):
        """Runs a command and returns the new state.

        Raises:
            NotRunning: If Equinox isn't running or is older than 0.10.0.
            Refused: If Equinox rejects the command, e.g. because the channel is hidden.
        """
        reply = exchange(self.path(), {"command": command, **args})
        if not reply.get("ok"):
            raise Refused(str(reply.get("message") or ""))
        return reply

    def state(self):
        return self.send("state")


class Translator:
    """The live translator. Unlike the other programs it listens on a port, because it also runs on Windows."""

    port = TRANSLATOR_PORT

    def send(self, command, **args):
        """Runs a command and returns the answer, which is the new state for most of them.

        Raises:
            NotRunning: If the translator isn't running.
            Refused: If it rejects the command, e.g. because the user speaks this language.
        """
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=TIMEOUT)
        try:
            connection.request("GET", f"/api/{command}?{urlencode(args)}")
            response = connection.getresponse()
            reply = json.loads(response.read())
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise NotRunning(str(e)) from e
        finally:
            connection.close()
        if response.status != 200:
            raise Refused(str(reply.get("error") or ""))
        return reply

    def state(self):
        return self.send("status")
