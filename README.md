# Rover

Turns your phone, tablet or Steam Deck into a stream deck for your Linux PC. Open a page in its browser, scan a code once, and you have buttons that switch scenes in [Orbit](https://github.com/newtox/orbit), play sounds in [Meteor](https://github.com/newtox/meteor), mute channels in [Equinox](https://github.com/newtox/equinox), translate your voice with [Pulsar](https://github.com/newtox/pulsar), open programs, control your music and press keyboard shortcuts.

> **Linux only.** The PC part runs on Linux. The device needs nothing but a browser.
>
> Unofficial project, not affiliated with Elgato.

![The deck on a phone](docs/phone.png)

## Features

- **No app needed**: works in the browser of any phone, tablet or second computer in your home network
- **Buttons show what's going on**: the current scene, a running stream with its time, muted channels, the sound that plays, the current song. Buttons of programs that aren't running are grayed out
- **Press and edit on the PC and on the device**: a click or tap runs the action. After **Edit**, it opens the button's editor instead, and you can drag buttons to another place. On the PC, a right-click edits too
- Up to 20 pages, from 2 × 3 to 4 × 8 buttons or your own grid up to 10 × 10 (*+ → Own grid …*). Hold the phone upright and the grid turns with it
- 47 icons, any emoji and any color
- **Paired by QR code**: only devices that entered your PIN can use the deck, and you can remove them or only let them press
- Several devices at once, changes show up everywhere right away
- Start at login, tray icon, dark, light and system theme with five accent colors
- **Updates itself**: the AppImage finds new releases and installs them with one click
- English and German interface

## Related programs

Rover is part of a set of programs for streaming on Linux. Each of them works on its own, and Rover has buttons for all of them:

- [Orbit](https://github.com/newtox/orbit): recording and streaming with scenes, like OBS
- [Meteor](https://github.com/newtox/meteor): a soundboard that plays into your microphone
- [Equinox](https://github.com/newtox/equinox): an audio mixer with virtual inputs and outputs, like Voicemeeter
- [Pulsar](https://github.com/newtox/pulsar): speaks another language live with an AI voice

## Requirements

- Linux. Python ≥ 3.10 with PySide6, jeepney and segno – only when not using the AppImage
- `pactl` (package `pulseaudio-utils`) for the volume buttons
- For the buttons of these programs: Orbit 0.9.0, Meteor 0.12.0, Equinox 0.10.0, Pulsar 0.1.0 (0.2.0 for translating others) or newer
- PC and device in the same network

## Installation

### AppImage (recommended)

1. Download `Rover-<version>-x86_64.AppImage` from the [latest release](https://github.com/newtox/rover/releases/latest)
2. Make it executable and start it:

```bash
chmod +x Rover-*-x86_64.AppImage
./Rover-*-x86_64.AppImage
```

On first start the app offers to add itself to your application menu.

### From the repository

```bash
git clone https://github.com/newtox/rover.git
cd rover
./install.sh
```

The script installs missing packages with `dnf`, copies the program to `~/.local/share/rover`, creates the `rover` command in `~/.local/bin` and adds an entry to your application menu. To update, run it again after `git pull`. Uninstall with `./install.sh --uninstall`.

### Run without installing

```bash
PYTHONPATH=src python3 -m rover
```

## Connecting a device

1. Click **Connect device** on the PC
2. Scan the QR code with the phone, or open the address below it in the browser and type in the PIN
3. In the browser menu, choose *Add to home screen* to start the deck like an app

The PIN only works while that window is open, and only once. *Devices → Devices …* lists all paired devices. Untick **May edit** to let a device only press buttons.

If the page doesn't load, a firewall may block the port. With firewalld:

```bash
sudo firewall-cmd --permanent --add-port=8790/tcp && sudo firewall-cmd --reload
```

**Screen turns off?** Browsers only let secure pages keep the screen on, and the deck runs over plain http in your network. Set a longer screen timeout on the phone, or on Android turn on *Stay awake* (while charging) in the developer options.

## What buttons can do

| Group | Actions |
|---|---|
| Orbit | Switch scene, show or hide a source, start and stop stream and recording, mute an audio channel or change its volume |
| Meteor | Play a sound, play a random one, stop all, record, hear sounds yourself |
| Equinox | Mute, solo or listen to a channel, route it to an output, change its volume |
| Pulsar | Speak another language with an AI voice, test it on your own headphones, translate on one output only, e.g. for the stream, translate what others say |
| Music and sound | Play/pause, previous and next track of any player (Spotify, browsers, VLC …), system volume, mute output or microphone |
| Computer | Open a program from the application menu, open a website, press a keyboard shortcut, go to another page |

Volume buttons repeat while you hold them.

![The PC window](docs/window.png)

## Keyboard shortcuts

A shortcut is written like `ctrl+shift+m`, `f13` or `meta+d`. In the PC window you can also click **Press keys …** and press it. Modifiers are `ctrl`, `shift`, `alt`, `altgr` and `meta`; the plus key is `plus`. `f13` to `f24` aren't on normal keyboards, so they make good hotkeys for Discord or games.

Rover presses them with a virtual keyboard at the kernel (`/dev/uinput`), so they work on X11 and Wayland and in every program. If a button says that Rover may not press keys yet, allow your user to use it. Having Steam's controller support installed usually does this already:

```bash
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/60-rover.rules
sudo modprobe uinput
sudo udevadm control --reload && sudo udevadm trigger --name-match=uinput
```

## Security

- The server only answers devices in private networks, even if your router forwards the port
- Everything except the pairing page needs a paired device. The PC only stores a hash of each device's key
- After five wrong PINs, pairing is locked for a minute
- Devices can't run commands. They can open programs from the application menu and web addresses, and press shortcuts. Only pair devices you trust
- The connection isn't encrypted, so don't use it in public Wi-Fi

## Updates

The AppImage checks GitHub for a new release a few seconds after it starts. If there is one, it asks whether to install it: Rover downloads the new AppImage, checks it against the release checksum, replaces the old file and restarts. If the file name contains the version, the new file gets the new version in its name, and the menu entry and the autostart entry are moved to it.

- *Help → Check for updates …* checks right away
- *Help → Check for updates at start* turns the automatic check off
- *Help → Show AppImage in file manager* opens the folder the AppImage is in (with `install.sh`: *Show installation folder*)
- *Skip this version* hides an update until the next one comes out
- When Rover starts hidden in the tray, the update shows up as a tray notification and the dialog opens when you open the window
- Installed with `install.sh`, Rover only tells you about the new version; update it the same way you installed it

## Files

- Settings, pages and devices: `~/.config/rover/config.json`
- If that file can't be read, it's kept as `config.json.broken` and Rover starts fresh

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check .
pytest
```

### Releasing a new version

1. Bump `__version__` in `src/rover/__init__.py` and commit
2. Tag and push:

```bash
git tag v0.1.0
git push origin v0.1.0
```

GitHub Actions runs the tests, builds the AppImage and the source archive, and publishes the release with generated notes.

To try a build without releasing, start the *Release* workflow manually under *Actions → Release → Run workflow*. The AppImage is then attached to the workflow run as an artifact.

### Project structure

```
src/rover/
├── __main__.py     entry point
├── app.py          startup, single instance and cleanup
├── constants.py    names and paths
├── config.py       loading/saving settings, pages and buttons
├── actions.py      everything a button can do
├── hub.py          pressing buttons and keeping their states up to date
├── clients.py      talking to Orbit, Meteor, Equinox and Pulsar
├── media.py        music players and system volume
├── keyboard.py     pressing shortcuts
├── programs.py     opening programs and websites
├── server.py       web server for the devices
├── pairing.py      PIN and paired devices
├── web_texts.py    texts of the page on the device
├── web/            the page on the device
├── i18n.py         translations
├── locales/        translation files (de.json, …)
├── desktop_entry.py  application menu and autostart entry
├── updater.py      update check and AppImage self-update
├── resources/      app icon and button icons
└── ui/
    ├── window.py     main window
    ├── grid.py       the buttons
    ├── grid_dialog.py  own grid size
    ├── button_dialog.py  button editor
    ├── devices.py    connecting and managing devices
    ├── tray.py       tray icon
    ├── update.py     update dialog
    ├── locate.py     show the AppImage or install folder in the file manager
    ├── icons.py      SVG icons
    └── style.py      stylesheet and themes
```

### Adding an action

Add an entry to `ACTIONS` in `src/rover/actions.py`. The PC window and the page on the device build their editors from it.

### Adding a translation

1. Copy `src/rover/locales/de.json` to `<code>.json` (e.g. `fr.json`)
2. Set `_language_name` and translate the values. Keep `{placeholders}` unchanged
3. Run `pytest`. It checks that every string is translated and the placeholders match

The new language shows up under *View → Language* automatically.

## Contributing

Bug reports and ideas are welcome as issues. If you want to change something yourself:

1. Fork the repository
2. Create a branch: `git checkout -b feature/your-feature`
3. Commit your changes: `git commit -m 'Add your feature'`
4. Push the branch: `git push origin feature/your-feature`
5. Open a pull request

How to run it locally is described under [Development](#development). For bigger changes, please open an issue first so we can talk about it.

## License

This project is licensed under the **Creative Commons Attribution-NonCommercial-ShareAlike (CC BY-NC-SA)** License.

- **License**: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)

By contributing, you agree that your contributions will be licensed under the same license.

## Contact

Have questions or found a bug?
- Open an issue on GitHub
- Or reach out to me at [justin.lys26@gmail.com](mailto:justin.lys26@gmail.com)
