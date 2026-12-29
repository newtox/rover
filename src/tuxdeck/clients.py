import json
import os
import socket
from pathlib import Path

TIMEOUT = 2.0
# TuxStudio answers from its emergency control after 1.5 s if its window hangs, and closing a recording
# can take longer.
TUXSTUDIO_TIMEOUT = 12.0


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


class TuxStudio:
    def path(self):
        return runtime_socket("tuxstudio-control.sock", f"tuxstudio-control-{os.getuid()}.sock")

    def send(self, command, **args):
        """Runs a tuxstudio ctl command and returns its data, if it has some.

        Raises:
            NotRunning: If TuxStudio isn't running.
            Refused: If TuxStudio rejects the command.
        """
        reply = exchange(self.path(), {"command": command, "args": args}, timeout=TUXSTUDIO_TIMEOUT)
        if not reply.get("ok"):
            raise Refused(str(reply.get("message") or ""))
        return reply.get("data") or {}

    def state(self):
        """TuxStudio's scenes, sources, audio channels, stream and recording.

        Raises:
            NotRunning: If TuxStudio isn't running or is older than 0.8.0.
        """
        try:
            return self.send("state")
        except Refused as e:
            raise TooOld(str(e)) from e


class TuxPad:
    def path(self):
        return qt_socket(f"tuxpad-{os.getuid()}")

    def send(self, command, **args):
        exchange(self.path(), {"cmd": command, **args}, answer=False)

    def state(self, sounds=False):
        """What TuxPad plays, whether it records, and the sound list if asked for.

        Raises:
            NotRunning: If TuxPad isn't running or is older than 0.11.0, which doesn't answer.
        """
        return exchange(self.path(), {"cmd": "status", "sounds": sounds})


class TuxMeeter:
    def path(self):
        return qt_socket(f"tuxmeeter-{os.getuid()}")

    def send(self, command, **args):
        """Runs a command and returns the new state.

        Raises:
            NotRunning: If TuxMeeter isn't running or is older than 0.9.0.
            Refused: If TuxMeeter rejects the command, e.g. because the channel is hidden.
        """
        reply = exchange(self.path(), {"command": command, **args})
        if not reply.get("ok"):
            raise Refused(str(reply.get("message") or ""))
        return reply

    def state(self):
        return self.send("state")
