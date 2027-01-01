from collections.abc import Callable
from dataclasses import dataclass, field

from . import keyboard, media, programs
from .clients import Equinox, Meteor, NotRunning, Orbit, Refused, TooOld, Translator
from .config import DeckError
from .i18n import current_language, tr
from .keyboard import Keyboard, KeyboardError
from .media import MediaError, Players

APPS = {"orbit": ("Orbit", "0.9.0"), "meteor": ("Meteor", "0.12.0"), "equinox": ("Equinox", "0.10.0"),
        "translator": ("Pulsar", "0.1.0")}


@dataclass
class Services:
    """Everything the actions control. Replaced in tests."""

    orbit: Orbit = field(default_factory=Orbit)
    meteor: Meteor = field(default_factory=Meteor)
    equinox: Equinox = field(default_factory=Equinox)
    translator: Translator = field(default_factory=Translator)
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


# Orbit

def orbit_scenes(services):
    return [(scene["name"], scene["name"]) for scene in services.app_state("orbit").get("scenes", [])]


def orbit_sources(services):
    scenes = services.app_state("orbit").get("scenes", [])
    names = [source["name"] for scene in scenes for source in scene["sources"]]
    return [(name, name) for name in dict.fromkeys(names)]


def orbit_channels(services):
    return [(channel["id"], channel["name"]) for channel in services.app_state("orbit").get("channels", [])]


def orbit_scene_state(data, action):
    scenes = data["orbit"]["scenes"]
    if not find(scenes, "name", action["scene"]):
        return {"missing": True}
    return {"on": scenes[data["orbit"]["scene"]]["name"] == action["scene"]}


def orbit_source_state(data, action):
    scene = data["orbit"]["scenes"][data["orbit"]["scene"]]
    source = find(scene["sources"], "name", action["source"])
    return {"on": source["visible"]} if source else {"missing": True}


def orbit_output_state(key):
    def state(data, _action):
        seconds = data["orbit"][key]
        return {"on": False} if seconds is None else {"on": True, "text": clock(seconds)}
    return state


def orbit_output(key, name):
    def run(services, _action):
        running = services.orbit.state()[key] is not None
        services.orbit.send(f"{'stop' if running else 'start'}-{name}")
    return run


def orbit_mute(services, action):
    channel = find(services.orbit.state()["channels"], "id", action["channel"])
    if channel is None:
        raise Refused(tr("This audio channel isn't in the current scene."))
    services.orbit.send("unmute" if channel["muted"] else "mute", channel=channel["id"])


def orbit_mute_state(data, action):
    channel = find(data["orbit"]["channels"], "id", action["channel"])
    return {"on": channel["muted"]} if channel else {"missing": True}


def orbit_volume(services, action):
    channel = find(services.orbit.state()["channels"], "id", action["channel"])
    if channel is None:
        raise Refused(tr("This audio channel isn't in the current scene."))
    services.orbit.send("volume", channel=channel["id"], db=channel["gain"] + float(action["step"]))


def orbit_volume_state(data, action):
    channel = find(data["orbit"]["channels"], "id", action["channel"])
    return {"text": decibels(channel["gain"])} if channel else {"missing": True}


# Meteor

def sounds(services):
    listed = services.app_state("meteor", sounds=True).get("sounds", [])
    listed = sorted(listed, key=lambda sound: (sound["category"].casefold(), sound["title"].casefold()))
    return [(str(sound["id"]), sound["title"], sound["category"]) for sound in listed]


# Equinox

SWITCHES = {"mute": lambda: tr("Mute"), "solo": lambda: tr("Solo"), "monitor": lambda: tr("Listen")}


def mixer_channels(services):
    return [(channel["key"], named(channel)) for channel in services.app_state("equinox").get("channels", [])]


def mixer_routes(services):
    channels = services.app_state("equinox").get("channels", [])
    outputs = [channel for channel in channels if "routes" not in channel]
    return [(f"{source['key']}>{target['key']}", f"{named(source)} → {named(target)}")
            for source in channels if "routes" in source for target in outputs]


def named(channel):
    """A mixer channel with its key and its own name, if it has one."""
    return channel["key"] if channel["name"] == channel["key"] else f"{channel['key']} · {channel['name']}"


def mixer_switches(services):
    return [(f"{channel['key']}:{switch}", f"{named(channel)}: {label()}")
            for channel in services.app_state("equinox").get("channels", [])
            for switch, label in SWITCHES.items() if switch in channel]


def split(text, separator):
    first, _, second = str(text).partition(separator)
    return first, second


def mixer_switch(services, action):
    channel, switch = split(action["switch"], ":")
    services.equinox.send("switch", channel=channel, switch=switch)


def mixer_switch_state(data, action):
    key, switch = split(action["switch"], ":")
    channel = find(data["equinox"]["channels"], "key", key)
    return {"on": channel[switch]} if channel and switch in channel else {"missing": True}


def mixer_route(services, action):
    channel, bus = split(action["route"], ">")
    services.equinox.send("route", channel=channel, bus=bus)


def mixer_route_state(data, action):
    key, bus = split(action["route"], ">")
    channels = data["equinox"]["channels"]
    channel = find(channels, "key", key)
    if not channel or not find(channels, "key", bus):
        return {"missing": True}
    return {"on": bus in channel.get("routes", [])}


def mixer_gain_state(data, action):
    channel = find(data["equinox"]["channels"], "key", action["channel"])
    return {"text": decibels(channel["gain"])} if channel else {"missing": True}


# Pulsar

def languages(services):
    """The languages the translator can speak, without the user's own one."""
    try:
        reply = services.translator.send("languages")
    except NotRunning:
        return []
    own = reply["speaks"].partition("-")[0]
    return [(code, name) for code, name in reply["languages"].items() if code.partition("-")[0] != own]


def translation_state(test):
    def state(data, action):
        translator = data["translator"]
        mine = translator["language"] == action["language"] and bool(translator["test_device"]) == test
        if not translator["running"] or not mine:
            return {"on": False}
        return {"on": True, "text": clock(translator["remaining"])}
    return state


def translation_test(services, action):
    running = services.translator.state()["running"]
    services.translator.send("stop" if running else "test", lang=action["language"])


def translation_outputs(services):
    """The outputs of the microphone. With a single one, there is nothing to choose."""
    try:
        outputs = services.translator.state().get("outputs", {})
    except NotRunning:
        return []
    return list(outputs.items()) if len(outputs) > 1 else []


def translation_output(services, action):
    chosen = services.translator.state().get("output") == action["output"]
    services.translator.send("output", only="" if chosen else action["output"])


def translation_output_state(data, action):
    translator = data["translator"]
    if action["output"] not in translator.get("outputs", {}):
        return {"missing": True}
    return {"on": translator["output"] == action["output"]}


def listening_state(data, _action):
    translator = data["translator"]
    # Pulsar can listen since 0.2.0.
    return {"on": translator["listening"]} if "listening" in translator else {"missing": True}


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


LANGUAGE = Field("language", lambda: tr("Language"), choices=languages, title=True)
STEP = Field("step", lambda: tr("Step in dB, negative is quieter"), "number", default=-2)

ACTIONS = {
    "orbit.scene": Action(
        "Orbit", lambda: tr("Switch scene"), "scene", lambda s, a: s.orbit.send("scene", scene=a["scene"]),
        ("orbit",), orbit_scene_state,
        (Field("scene", lambda: tr("Scene"), choices=orbit_scenes, title=True),)),
    "orbit.source": Action(
        "Orbit", lambda: tr("Show or hide source"), "eye",
        lambda s, a: s.orbit.send("source", source=a["source"]), ("orbit",), orbit_source_state,
        (Field("source", lambda: tr("Source"), choices=orbit_sources, title=True),)),
    "orbit.stream": Action("Orbit", lambda: tr("Stream"), "stream", orbit_output("stream", "stream"),
                               ("orbit",), orbit_output_state("stream")),
    "orbit.recording": Action(
        "Orbit", lambda: tr("Recording"), "record", orbit_output("recording", "recording"),
        ("orbit",), orbit_output_state("recording")),
    "orbit.mute": Action(
        "Orbit", lambda: tr("Mute audio channel"), "mic_off", orbit_mute, ("orbit",), orbit_mute_state,
        (Field("channel", lambda: tr("Audio channel"), choices=orbit_channels, title=True),)),
    "orbit.volume": Action(
        "Orbit", lambda: tr("Audio channel louder or quieter"), "fader", orbit_volume,
        ("orbit",), orbit_volume_state,
        (Field("channel", lambda: tr("Audio channel"), choices=orbit_channels, title=True), STEP), repeat=True),

    "meteor.play": Action(
        "Meteor", lambda: tr("Play sound"), "sound", lambda s, a: s.meteor.send("play", id=int(a["sound"])),
        ("meteor",), lambda data, a: {"on": int(a["sound"]) in data["meteor"]["playing"]},
        (Field("sound", lambda: tr("Sound"), choices=sounds, title=True),)),
    "meteor.random": Action("Meteor", lambda: tr("Random sound"), "dice", lambda s, a: s.meteor.send("random"),
                            ("meteor",)),
    "meteor.stop": Action("Meteor", lambda: tr("Stop sounds"), "stop", lambda s, a: s.meteor.send("stop"),
                          ("meteor",)),
    "meteor.record": Action(
        "Meteor", lambda: tr("Record sound"), "record", lambda s, a: s.meteor.send("record"), ("meteor",),
        lambda data, a: {"on": data["meteor"]["recording"]}),
    "meteor.listen": Action(
        "Meteor", lambda: tr("Hear sounds myself"), "headphones", lambda s, a: s.meteor.send("listen"),
        ("meteor",), lambda data, a: {"on": data["meteor"]["listen"]}),

    "equinox.switch": Action(
        "Equinox", lambda: tr("Mute, solo or listen"), "mic_off", mixer_switch, ("equinox",), mixer_switch_state,
        (Field("switch", lambda: tr("Channel"), choices=mixer_switches, title=True),)),
    "equinox.route": Action(
        "Equinox", lambda: tr("Route channel to output"), "route", mixer_route, ("equinox",), mixer_route_state,
        (Field("route", lambda: tr("Route"), choices=mixer_routes, title=True),)),
    "equinox.gain": Action(
        "Equinox", lambda: tr("Channel louder or quieter"), "fader",
        lambda s, a: s.equinox.send("gain", channel=a["channel"], step=float(a["step"])),
        ("equinox",), mixer_gain_state,
        (Field("channel", lambda: tr("Channel"), choices=mixer_channels, title=True), STEP), repeat=True),

    "translator.toggle": Action(
        "Pulsar", lambda: tr("Translate my voice"), "chat",
        lambda s, a: s.translator.send("toggle", lang=a["language"]), ("translator",), translation_state(False),
        (LANGUAGE,)),
    "translator.test": Action(
        "Pulsar", lambda: tr("Hear the translation myself"), "headphones", translation_test,
        ("translator",), translation_state(True), (LANGUAGE,)),
    "translator.output": Action(
        "Pulsar", lambda: tr("Translate on one output only"), "route", translation_output,
        ("translator",), translation_output_state,
        (Field("output", lambda: tr("Output"), choices=translation_outputs, title=True),)),
    "translator.listen": Action(
        "Pulsar", lambda: tr("Translate what others say"), "headphones", lambda s, _a: s.translator.send("listen"),
        ("translator",), listening_state),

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
    if action.get("type") == "orbit.mute" and action.get("channel") == "mic":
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
        raise DeckError(tr("{app} is too old for Rover. It needs version {version} or newer.",
                           app=app, version=version)) from None
    except NotRunning:
        raise DeckError(tr("{app} isn't running.", app=app)) from None
    except Refused as e:
        raise DeckError(str(e) or tr("That didn't work.")) from None
    except KeyboardError as e:
        messages = {"access": tr("Rover may not press keys yet. See “Keyboard shortcuts” in the README."),
                    "keys": tr("Your keyboard layout doesn't have this key.")}
        raise DeckError(messages.get(str(e), str(e))) from None
    except MediaError as e:
        no_player = str(e) == "no player"
        raise DeckError(tr("No music player is open.") if no_player else str(e)) from None
    except (OSError, KeyError, TypeError, ValueError) as e:
        raise DeckError(tr("That didn't work.") + f" ({e})") from None
