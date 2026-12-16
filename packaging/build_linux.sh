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

entry=main.py
[ -f "$entry" ] || entry=airplane_client.py
.venv/bin/pyinstaller --noconfirm --onedir --windowed --name airplane-remote "$entry"

# Start it once: still running after 8 s means it did not crash on launch.
rc=0; xvfb-run -a timeout 8 dist/airplane-remote/airplane-remote || rc=$?
[ "$rc" -eq 124 ] || { echo "Built app failed to start (exit $rc)"; exit 1; }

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
