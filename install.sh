#!/usr/bin/env bash
set -e

SRC="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/.local/share/rover"
BIN="$HOME/.local/bin/rover"
DESKTOP="$HOME/.local/share/applications/rover.desktop"
ICON="$HOME/.local/share/icons/hicolor/256x256/apps/rover.png"
OLD_IDS=(tuxdeck)

if [ "$1" = "--uninstall" ]; then
    pkill -f "python3 -m rover" 2>/dev/null || true
    rm -rf "$APP_DIR" "$BIN" "$DESKTOP" "$ICON" "$HOME/.config/autostart/rover.desktop"
    for OLD in "${OLD_IDS[@]}"; do
        [ -L "$HOME/.local/bin/$OLD" ] && rm -f "$HOME/.local/bin/$OLD"
    done
    echo "Rover removed. Your settings are kept in ~/.config/rover"
    exit 0
fi

pkgs=()
command -v pactl   >/dev/null || pkgs+=(pulseaudio-utils)
python3 -c "import PySide6" 2>/dev/null || pkgs+=(python3-pyside6)
python3 -c "import jeepney" 2>/dev/null || pkgs+=(python3-jeepney)

if [ ${#pkgs[@]} -gt 0 ]; then
    echo "Missing packages: ${pkgs[*]}"
    if command -v dnf >/dev/null; then
        sudo dnf install -y "${pkgs[@]}"
    else
        echo "Please install these packages with your package manager and run this script again."
        exit 1
    fi
    if ! python3 -c "import PySide6" 2>/dev/null; then
        python3 -m pip install --user PySide6-Essentials
    fi
fi
python3 -c "import segno" 2>/dev/null || python3 -m pip install --user segno || echo "segno not installed – connect devices by address and PIN instead of the QR code."

rm -rf "$APP_DIR"
mkdir -p "$APP_DIR" "$(dirname "$BIN")" "$(dirname "$DESKTOP")"
cp -r "$SRC/src/rover" "$APP_DIR/"
find "$APP_DIR" -name "__pycache__" -type d -prune -exec rm -rf {} +

cat > "$BIN" <<EOS
#!/bin/sh
PYTHONPATH="$APP_DIR\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m rover "\$@"
EOS
chmod 755 "$BIN"

install -Dm644 "$SRC/data/rover.png" "$ICON"
sed "s|^Exec=.*|Exec=$BIN|" "$SRC/data/rover.desktop" > "$DESKTOP"

# Rover was called TuxDeck before. The old command stays as a link, so hotkeys that use it keep working.
for OLD in "${OLD_IDS[@]}"; do
    if [ -d "$HOME/.local/share/$OLD" ] || [ -L "$HOME/.local/bin/$OLD" ]; then
        rm -rf "$HOME/.local/share/$OLD" "$HOME/.local/share/applications/$OLD.desktop" \
            "$HOME/.local/share/icons/hicolor/256x256/apps/$OLD.png" "$HOME/.local/bin/$OLD"
        ln -s "$BIN" "$HOME/.local/bin/$OLD"
        echo "Replaced $OLD. Rover takes over its settings on the first start."
    fi
done
update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true

echo
echo "Done! Start Rover from your application menu or with: rover"
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) echo "Note: ~/.local/bin is not in your PATH – use the full path $BIN." ;;
esac
