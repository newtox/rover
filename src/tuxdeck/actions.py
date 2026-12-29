from collections.abc import Callable
from dataclasses import dataclass, field

from . import keyboard, media, programs
from .clients import NotRunning, Refused, TooOld, TuxMeeter, TuxPad, TuxStudio
from .config import DeckError
from .i18n import current_language, tr
from .keyboard import Keyboard, KeyboardError
from .media import MediaError, Players

APPS = {"tuxstudio": ("TuxStudio", "0.8.0"), "tuxpad": ("TuxPad", "0.11.0"), "tuxmeeter": ("TuxMeeter", "0.9.0")}


@dataclass
class Services:
    """Everything the actions control. Replaced in tests."""

    tuxstudio: TuxStudio = field(default_factory=TuxStudio)
    tuxpad: TuxPad = field(default_factory=TuxPad)
    tuxmeeter: TuxMeeter = field(default_factory=TuxMeeter)
    players: Players = field(default_factory=Players)
    keyboard: Keyboard = field(default_factory=Keyboard)

    def app_state(self, app, **args):
        """The app's state, or an empty one if it isn't running, for lists to choose from."""
        try:
            return getattr(self, app).state(**args)
        except NotRunning:
            return {}


@dataclass
class Field:
    """Something to fill in for an action. choices returns (value, text) pairs from the running program."""

    name: str
    label: Callable
    kind: str = "choice"
    choices: Callable | None = None
    default: str | int = ""
    # The chosen text becomes the button's label, unless the user sets one.
    title: bool = False


@dataclass
class Action:
    """What a button can do.

    run gets the services and the button's settings. state gets what hub.py collected from the sources
    and the settings, and returns on, text or missing for the button.
    """

    group: str
    label: Callable
    icon: str
    run: Callable
    sources: tuple = ()
    state: Callable = lambda data, action: {}
    fields: tuple = ()
    # Holding the button down repeats the action, e.g. for volume.
    repeat: bool = False


def clock(seconds):
    """A running time as 1:02:03 or 2:03."""
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


def find(items, key, value):
    return next((item for item in items or [] if str(item.get(key)) == str(value)), None)


def decibels(gain):
    return "−∞" if gain <= -60 else f"{gain:+.1f} dB"


# TuxStudio

def tuxstudio_scenes(services):
    return [(scene["name"], scene["name"]) for scene in services.app_state("tuxstudio").get("scenes", [])]


def tuxstudio_sources(services):
    scenes = services.app_state("tuxstudio").get("scenes", [])
    names = [source["name"] for scene in scenes for source in scene["sources"]]
    return [(name, name) for name in dict.fromkeys(names)]


def tuxstudio_channels(services):
    return [(channel["id"], channel["name"]) for channel in services.app_state("tuxstudio").get("channels", [])]


def tuxstudio_scene_state(data, action):
    scenes = data["tuxstudio"]["scenes"]
    if not find(scenes, "name", action["scene"]):
        return {"missing": True}
    return {"on": scenes[data["tuxstudio"]["scene"]]["name"] == action["scene"]}


def tuxstudio_source_state(data, action):
    scene = data["tuxstudio"]["scenes"][data["tuxstudio"]["scene"]]
    source = find(scene["sources"], "name", action["source"])
    return {"on": source["visible"]} if source else {"missing": True}


def tuxstudio_output_state(key):
    def state(data, _action):
        seconds = data["tuxstudio"][key]
        return {"on": False} if seconds is None else {"on": True, "text": clock(seconds)}
    return state


def tuxstudio_output(key, name):
    def run(services, _action):
        running = services.tuxstudio.state()[key] is not None
        services.tuxstudio.send(f"{'stop' if running else 'start'}-{name}")
    return run


def tuxstudio_mute(services, action):
    channel = find(services.tuxstudio.state()["channels"], "id", action["channel"])
    if channel is None:
        raise Refused(tr("This audio channel isn't in the current scene."))
    services.tuxstudio.send("unmute" if channel["muted"] else "mute", channel=channel["id"])


def tuxstudio_mute_state(data, action):
    channel = find(data["tuxstudio"]["channels"], "id", action["channel"])
    return {"on": channel["muted"]} if channel else {"missing": True}


def tuxstudio_volume(services, action):
    channel = find(services.tuxstudio.state()["channels"], "id", action["channel"])
    if channel is None:
        raise Refused(tr("This audio channel isn't in the current scene."))
    services.tuxstudio.send("volume", channel=channel["id"], db=channel["gain"] + float(action["step"]))


def tuxstudio_volume_state(data, action):
    channel = find(data["tuxstudio"]["channels"], "id", action["channel"])
    return {"text": decibels(channel["gain"])} if channel else {"missing": True}


# TuxPad

def sounds(services):
    listed = services.app_state("tuxpad", sounds=True).get("sounds", [])
    listed = sorted(listed, key=lambda sound: (sound["category"].casefold(), sound["title"].casefold()))
    return [(str(sound["id"]), sound["title"], sound["category"]) for sound in listed]


# TuxMeeter

SWITCHES = {"mute": lambda: tr("Mute"), "solo": lambda: tr("Solo"), "monitor": lambda: tr("Listen")}


def mixer_channels(services):
    return [(channel["key"], named(channel)) for channel in services.app_state("tuxmeeter").get("channels", [])]


def mixer_routes(services):
    channels = services.app_state("tuxmeeter").get("channels", [])
    outputs = [channel for channel in channels if "routes" not in channel]
    return [(f"{source['key']}>{target['key']}", f"{named(source)} → {named(target)}")
            for source in channels if "routes" in source for target in outputs]


def named(channel):
    """A mixer channel with its key and its own name, if it has one."""
    return channel["key"] if channel["name"] == channel["key"] else f"{channel['key']} · {channel['name']}"


def mixer_switches(services):
    return [(f"{channel['key']}:{switch}", f"{named(channel)}: {label()}")
            for channel in services.app_state("tuxmeeter").get("channels", [])
            for switch, label in SWITCHES.items() if switch in channel]


def split(text, separator):
    first, _, second = str(text).partition(separator)
    return first, second


def mixer_switch(services, action):
    channel, switch = split(action["switch"], ":")
    services.tuxmeeter.send("switch", channel=channel, switch=switch)


def mixer_switch_state(data, action):
    key, switch = split(action["switch"], ":")
    channel = find(data["tuxmeeter"]["channels"], "key", key)
    return {"on": channel[switch]} if channel and switch in channel else {"missing": True}


def mixer_route(services, action):
    channel, bus = split(action["route"], ">")
    services.tuxmeeter.send("route", channel=channel, bus=bus)


def mixer_route_state(data, action):
    key, bus = split(action["route"], ">")
    channels = data["tuxmeeter"]["channels"]
    channel = find(channels, "key", key)
    if not channel or not find(channels, "key", bus):
        return {"missing": True}
    return {"on": bus in channel.get("routes", [])}


def mixer_gain_state(data, action):
    channel = find(data["tuxmeeter"]["channels"], "key", action["channel"])
    return {"text": decibels(channel["gain"])} if channel else {"missing": True}


# Computer

def program_choices(_services):
    found = programs.entries(current_language())
    return sorted(((key, entry["name"]) for key, entry in found.items()), key=lambda item: item[1].casefold())


def start_program(_services, action):
    entry = programs.entries().get(action["program"])
    if entry is None:
        raise Refused(tr("This program isn't installed any more."))
    programs.start(entry["command"], entry["folder"])


def press_keys(services, action):
    services.keyboard.press(keyboard.key_codes(action["keys"], keyboard.read_layout(*keyboard.current_layout())))


def volume_state(data, _action):
    return {"text": f"{data['volume']} %"} if data["volume"] is not None else {}


def media_state(data, _action):
    return {"on": data["media"]["playing"], "text": data["media"]["title"]}


STEP = Field("step", lambda: tr("Step in dB, negative is quieter"), "number", default=-2)

ACTIONS = {
    "tuxstudio.scene": Action(
        "TuxStudio", lambda: tr("Switch scene"), "scene", lambda s, a: s.tuxstudio.send("scene", scene=a["scene"]),
        ("tuxstudio",), tuxstudio_scene_state,
        (Field("scene", lambda: tr("Scene"), choices=tuxstudio_scenes, title=True),)),
    "tuxstudio.source": Action(
        "TuxStudio", lambda: tr("Show or hide source"), "eye",
        lambda s, a: s.tuxstudio.send("source", source=a["source"]), ("tuxstudio",), tuxstudio_source_state,
        (Field("source", lambda: tr("Source"), choices=tuxstudio_sources, title=True),)),
    "tuxstudio.stream": Action("TuxStudio", lambda: tr("Stream"), "stream", tuxstudio_output("stream", "stream"),
                               ("tuxstudio",), tuxstudio_output_state("stream")),
    "tuxstudio.recording": Action(
        "TuxStudio", lambda: tr("Recording"), "record", tuxstudio_output("recording", "recording"),
        ("tuxstudio",), tuxstudio_output_state("recording")),
    "tuxstudio.mute": Action(
        "TuxStudio", lambda: tr("Mute audio channel"), "mic_off", tuxstudio_mute, ("tuxstudio",), tuxstudio_mute_state,
        (Field("channel", lambda: tr("Audio channel"), choices=tuxstudio_channels, title=True),)),
    "tuxstudio.volume": Action(
        "TuxStudio", lambda: tr("Audio channel louder or quieter"), "fader", tuxstudio_volume,
        ("tuxstudio",), tuxstudio_volume_state,
        (Field("channel", lambda: tr("Audio channel"), choices=tuxstudio_channels, title=True), STEP), repeat=True),

    "tuxpad.play": Action(
        "TuxPad", lambda: tr("Play sound"), "sound", lambda s, a: s.tuxpad.send("play", id=int(a["sound"])),
        ("tuxpad",), lambda data, a: {"on": int(a["sound"]) in data["tuxpad"]["playing"]},
        (Field("sound", lambda: tr("Sound"), choices=sounds, title=True),)),
    "tuxpad.random": Action("TuxPad", lambda: tr("Random sound"), "dice", lambda s, a: s.tuxpad.send("random"),
                            ("tuxpad",)),
    "tuxpad.stop": Action("TuxPad", lambda: tr("Stop sounds"), "stop", lambda s, a: s.tuxpad.send("stop"),
                          ("tuxpad",)),
    "tuxpad.record": Action(
        "TuxPad", lambda: tr("Record sound"), "record", lambda s, a: s.tuxpad.send("record"), ("tuxpad",),
        lambda data, a: {"on": data["tuxpad"]["recording"]}),
    "tuxpad.listen": Action(
        "TuxPad", lambda: tr("Hear sounds myself"), "headphones", lambda s, a: s.tuxpad.send("listen"),
        ("tuxpad",), lambda data, a: {"on": data["tuxpad"]["listen"]}),

    "tuxmeeter.switch": Action(
        "TuxMeeter", lambda: tr("Mute, solo or listen"), "mic_off", mixer_switch, ("tuxmeeter",), mixer_switch_state,
        (Field("switch", lambda: tr("Channel"), choices=mixer_switches, title=True),)),
    "tuxmeeter.route": Action(
        "TuxMeeter", lambda: tr("Route channel to output"), "route", mixer_route, ("tuxmeeter",), mixer_route_state,
        (Field("route", lambda: tr("Route"), choices=mixer_routes, title=True),)),
    "tuxmeeter.gain": Action(
        "TuxMeeter", lambda: tr("Channel louder or quieter"), "fader",
        lambda s, a: s.tuxmeeter.send("gain", channel=a["channel"], step=float(a["step"])),
        ("tuxmeeter",), mixer_gain_state,
        (Field("channel", lambda: tr("Channel"), choices=mixer_channels, title=True), STEP), repeat=True),

    "media.play": Action("media", lambda: tr("Play/pause"), "play", lambda s, a: s.players.send("play"),
                         ("media",), media_state),
    "media.previous": Action("media", lambda: tr("Previous track"), "previous",
                             lambda s, a: s.players.send("previous"), ("media",)),
    "media.next": Action("media", lambda: tr("Next track"), "next", lambda s, a: s.players.send("next"), ("media",)),
    "volume.down": Action("media", lambda: tr("Volume down"), "volume_down", lambda s, a: media.change_volume(-4),
                          ("volume",), volume_state, repeat=True),
    "volume.up": Action("media", lambda: tr("Volume up"), "volume_up", lambda s, a: media.change_volume(4),
                        ("volume",), volume_state, repeat=True),
    "volume.mute": Action("media", lambda: tr("Mute output"), "volume_off", lambda s, a: media.toggle_mute("sink"),
                          ("output",), lambda data, a: {"on": bool(data["output"])}),
    "volume.mic": Action("media", lambda: tr("Mute microphone"), "mic_off", lambda s, a: media.toggle_mute("source"),
                         ("input",), lambda data, a: {"on": bool(data["input"])}),

    "program": Action(
        "computer", lambda: tr("Open program"), "app", start_program,
        fields=(Field("program", lambda: tr("Program"), choices=program_choices, title=True),)),
    "link": Action("computer", lambda: tr("Open website"), "link", lambda s, a: programs.open_link(a["url"]),
                   fields=(Field("url", lambda: tr("Address"), "url", default="https://"),)),
    "keys": Action("computer", lambda: tr("Press shortcut"), "keyboard", press_keys,
                   fields=(Field("keys", lambda: tr("Shortcut"), "keys"),)),
    # The devices switch the page themselves, so nothing runs here.
    "page": Action("computer", lambda: tr("Go to page"), "page", lambda s, a: None,
                   fields=(Field("page", lambda: tr("Page"), "page", title=True),)),
}


def group_label(group):
    return {"media": tr("Music and sound"), "computer": tr("Computer")}.get(group, group)


def check(action):
    """Checks that a button's action exists and has everything it needs, and returns only those settings.

    Raises:
        DeckError: If something is missing or not allowed.
    """
    kind = ACTIONS.get(action.get("type"))
    if kind is None:
        raise DeckError(tr("Unknown action."))
    clean = {"type": action["type"]}
    for item in kind.fields:
        value = action.get(item.name, "")
        if item.kind == "number":
            try:
                value = max(-60.0, min(60.0, float(str(value).replace(",", "."))))
            except ValueError:
                raise DeckError(tr("“{field}” has to be a number.", field=item.label())) from None
            value = int(value) if value == int(value) else value
        else:
            value = str(value).strip()
            if not value or value == item.default:
                raise DeckError(tr("Please fill in “{field}”.", field=item.label()))
        if item.kind == "url" and not value.lower().startswith(("http://", "https://")):
            raise DeckError(tr("The address has to start with http:// or https://."))
        if item.kind == "keys":
            try:
                keyboard.parse(value)
            except KeyboardError:
                raise DeckError(tr("This isn't a shortcut that can be pressed.")) from None
        clean[item.name] = value
        if item.title and action.get("title"):
            clean["title"] = str(action["title"])[:80]
    return clean


def catalog():
    """All actions for the editors: type, group, label, icon and the fields to fill in."""
    return [{
        "type": name, "group": group_label(kind.group), "label": kind.label(), "icon": kind.icon,
        "fields": [{"name": f.name, "label": f.label(), "kind": f.kind, "default": f.default, "title": f.title}
                   for f in kind.fields],
    } for name, kind in ACTIONS.items()]


def choices(services, action_type, field_name):
    """What can be chosen for a field, from the running program.

    Returns:
        Dicts with value, text and optionally group.
    """
    kind = ACTIONS.get(action_type)
    wanted = next((f for f in kind.fields if f.name == field_name), None) if kind else None
    if wanted is None or wanted.choices is None:
        return []
    return [dict(zip(("value", "text", "group"), choice, strict=False)) for choice in wanted.choices(services)]


def describe(action):
    """The label for a button without its own one: what was chosen, otherwise the action's name."""
    if action.get("title"):
        return action["title"]
    if action.get("type") == "link":
        return str(action.get("url", "")).split("//", 1)[-1].removeprefix("www.").split("/")[0]
    if action.get("type") == "keys":
        return "+".join(part.capitalize() for part in str(action.get("keys", "")).split("+"))
    if action.get("type") == "tuxstudio.mute" and action.get("channel") == "mic":
        return tr("Microphone")
    kind = ACTIONS.get(action.get("type"))
    return kind.label() if kind else "?"


def run(services, action):
    """Runs a button's action.

    Raises:
        DeckError: If it didn't work, with a message for the user.
    """
    kind = ACTIONS.get(action.get("type"))
    if kind is None:
        raise DeckError(tr("Unknown action."))
    app, version = APPS.get(action["type"].split(".")[0], ("", ""))
    try:
        kind.run(services, action)
    except TooOld:
        raise DeckError(tr("{app} is too old for TuxDeck. It needs version {version} or newer.",
                           app=app, version=version)) from None
    except NotRunning:
        raise DeckError(tr("{app} isn't running.", app=app)) from None
    except Refused as e:
        raise DeckError(str(e) or tr("That didn't work.")) from None
    except KeyboardError as e:
        messages = {"access": tr("TuxDeck may not press keys yet. See “Keyboard shortcuts” in the README."),
                    "keys": tr("Your keyboard layout doesn't have this key.")}
        raise DeckError(messages.get(str(e), str(e))) from None
    except MediaError as e:
        no_player = str(e) == "no player"
        raise DeckError(tr("No music player is open.") if no_player else str(e)) from None
    except (OSError, KeyError, TypeError, ValueError) as e:
        raise DeckError(tr("That didn't work.") + f" ({e})") from None
