#!/usr/bin/env bash
# Installs the Airplane Remote launcher (app menu + Desktop icon) for the current user.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/share/airplane-remote"
APPS="$HOME/.local/share/applications"
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"

command -v python3 >/dev/null || sudo apt install -y python3
python3 -c "import tkinter" 2>/dev/null || sudo apt install -y python3-tk
command -v adb >/dev/null || sudo apt install -y adb

mkdir -p "$DEST" "$APPS" "$DESK"
install -m 755 "$SRC/airplane_client.py" "$DEST/airplane_client.py"
install -m 644 "$SRC/airplane-remote.svg" "$DEST/airplane-remote.svg"

cat > "$APPS/airplane-remote.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Airplane Remote
Comment=Toggle airplane mode on your Android phone
Exec=python3 $DEST/airplane_client.py
Icon=$DEST/airplane-remote.svg
Terminal=false
Categories=Utility;Network;
StartupNotify=true
DESKTOP
chmod +x "$APPS/airplane-remote.desktop"

cp "$APPS/airplane-remote.desktop" "$DESK/airplane-remote.desktop"
chmod +x "$DESK/airplane-remote.desktop"
# Mark as trusted (XFCE / GNOME); ignore errors on other desktops
gio set "$DESK/airplane-remote.desktop" metadata::trusted true 2>/dev/null || true
gio set "$DESK/airplane-remote.desktop" metadata::xfce-exe-checksum \
    "$(sha256sum "$DESK/airplane-remote.desktop" | awk '{print $1}')" 2>/dev/null || true
update-desktop-database "$APPS" 2>/dev/null || true

echo "Done. Find 'Airplane Remote' in the app menu or on the Desktop."
