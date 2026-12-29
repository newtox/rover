#!/usr/bin/env bash
set -e

SRC="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$HOME/.local/share/tuxdeck"
BIN="$HOME/.local/bin/tuxdeck"
DESKTOP="$HOME/.local/share/applications/tuxdeck.desktop"
ICON="$HOME/.local/share/icons/hicolor/256x256/apps/tuxdeck.png"

if [ "$1" = "--uninstall" ]; then
    pkill -f "python3 -m tuxdeck" 2>/dev/null || true
    rm -rf "$APP_DIR" "$BIN" "$DESKTOP" "$ICON" "$HOME/.config/autostart/tuxdeck.desktop"
    echo "TuxDeck removed. Your settings are kept in ~/.config/tuxdeck"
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
cp -r "$SRC/src/tuxdeck" "$APP_DIR/"
find "$APP_DIR" -name "__pycache__" -type d -prune -exec rm -rf {} +

cat > "$BIN" <<EOS
#!/bin/sh
PYTHONPATH="$APP_DIR\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m tuxdeck "\$@"
EOS
chmod 755 "$BIN"

install -Dm644 "$SRC/data/tuxdeck.png" "$ICON"
sed "s|^Exec=.*|Exec=$BIN|" "$SRC/data/tuxdeck.desktop" > "$DESKTOP"
update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true

echo
echo "Done! Start TuxDeck from your application menu or with: tuxdeck"
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) echo "Note: ~/.local/bin is not in your PATH – use the full path $BIN." ;;
esac
