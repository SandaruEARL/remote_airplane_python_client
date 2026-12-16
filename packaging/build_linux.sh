#!/usr/bin/env bash
# Builds .deb, .rpm and AppImage into ./out. Run from the repo root.
set -euo pipefail

NFPM=2.47.0
APPIMAGETOOL=1.9.1
if [[ "${GITHUB_REF_TYPE:-}" == tag ]]; then VERSION="${GITHUB_REF_NAME#*v}"; else VERSION=0.0.0; fi
export VERSION

python3 -m venv .venv
.venv/bin/pip install --upgrade pip pyinstaller
if [ -f requirements.txt ]; then .venv/bin/pip install -r requirements.txt; fi

# PySide6 is not bundled: the app downloads it when the user picks that engine. PyInstaller cannot
# see which standard-library modules PySide6 needs, so list them from a throwaway install.
qt=$(.venv/bin/python -c "import engine; print(engine.PYSIDE_VERSION)")
.venv/bin/pip install --quiet --target .qt-probe "PySide6_Essentials==$qt"
hidden=$(PYTHONPATH=.qt-probe .venv/bin/python packaging/qt_stdlib.py)

# shiboken's signature bootstrap imports these at runtime; the probe does not catch them
for m in __future__ typing inspect enum dis opcode ast tokenize keyword linecache traceback textwrap importlib.metadata zipfile; do
  hidden="$hidden --hidden-import $m"
done

entry=main.py
[ -f "$entry" ] || entry=airplane_client.py
.venv/bin/pyinstaller --noconfirm --onedir --windowed --name airplane-remote \
  --exclude-module PySide6 --exclude-module shiboken6 $hidden "$entry"

# Start it with each engine: the controller logs "not paired" once the UI is up and running.
smoke() {
  rm -f "$HOME/airplane_remote.log"
  local rc=0
  xvfb-run -a timeout "$2" env AIRPLANE_ENGINE="$1" QT_QPA_PLATFORM=offscreen \
    dist/airplane-remote/airplane-remote || rc=$?
  if [ "$rc" -ne 124 ] || ! grep -qs "not paired" "$HOME/airplane_remote.log"; then
    echo "Built app failed to start with engine $1 (exit $rc)"; exit 1
  fi
}
smoke tk 8
smoke qt 60     # downloads PySide6 from PyPI, then loads it from outside the bundle

mkdir -p out tools
curl -fsSL "https://github.com/goreleaser/nfpm/releases/download/v$NFPM/nfpm_${NFPM}_Linux_x86_64.tar.gz" |
  tar -xz -C tools nfpm
for fmt in deb rpm; do
  tools/nfpm package -f packaging/nfpm.yaml -p "$fmt" -t out/
done

app=AppDir
mkdir -p "$app"
cp -a dist/airplane-remote/. "$app/"
cp packaging/airplane-remote.desktop "$app/"
cp airplane-remote.svg "$app/"
sed -i 's|^Exec=.*|Exec=airplane-remote|' "$app/airplane-remote.desktop"
ln -s airplane-remote "$app/AppRun"
curl -fsSL -o tools/appimagetool \
  "https://github.com/AppImage/appimagetool/releases/download/$APPIMAGETOOL/appimagetool-x86_64.AppImage"
chmod +x tools/appimagetool
ARCH=x86_64 tools/appimagetool --appimage-extract-and-run "$app" "out/AirplaneRemote-$VERSION-x86_64.AppImage"