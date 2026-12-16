#!/usr/bin/env bash
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/share/airplane-remote"
APPS="$HOME/.local/share/applications"
[ "$(id -u)" -ne 0 ] || { echo "Run without sudo; you will be asked when needed."; exit 1; }

SUDO="$(command -v sudo || command -v doas || true)"
if   command -v apt-get >/dev/null; then $SUDO apt-get update; $SUDO apt-get install -y python3 python3-venv python3-tk libxcb-cursor0
elif command -v dnf     >/dev/null; then $SUDO dnf install -y python3 python3-tkinter xcb-util-cursor
elif command -v pacman  >/dev/null; then $SUDO pacman -S --needed --noconfirm python tk xcb-util-cursor
elif command -v zypper  >/dev/null; then $SUDO zypper --non-interactive install python3 python3-tk libxcb-cursor0
else echo "Unknown distro: make sure Python 3 with venv and xcb-cursor are installed."
fi

mkdir -p "$DEST" "$APPS"
cp -r "$SRC"/{main.py,model.py,controller.py,engine.py,signals.py,services,views,views_tk,requirements.txt,airplane-remote.svg} "$DEST/"
python3 -m venv "$DEST/venv"
"$DEST/venv/bin/pip" install -r "$DEST/requirements.txt"

cat > "$APPS/airplane-remote.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Airplane Remote
Exec="$DEST/venv/bin/python" "$DEST/main.py"
Icon=$DEST/airplane-remote.svg
Terminal=false
Categories=Utility;Network;
DESKTOP
update-desktop-database "$APPS" 2>/dev/null || true
echo "Done. Find 'Airplane Remote' in the app menu."
