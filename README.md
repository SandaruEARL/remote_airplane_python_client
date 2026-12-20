# AirplaneRemote Desktop Client

[![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![tkinter](https://img.shields.io/badge/UI-tkinter-informational)](https://docs.python.org/3/library/tkinter.html)
[![PySide6](https://img.shields.io/badge/UI-PySide6-41CD52?logo=qt&logoColor=white)](https://doc.qt.io/qtforpython-6/)

AirplaneRemote Desktop Client is a free Windows and Linux app that controls the [AirplaneRemote](https://github.com/SandaruEARL/AirplaneRemote) Android app from your computer. Switch the radios of your phone (airplane mode, mobile data, Wi-Fi, Bluetooth, hotspot) and rotate the mobile connection with one click. Use it only on a phone you own.

## New user?

Install the [AirplaneRemote](https://github.com/SandaruEARL/AirplaneRemote) app on your phone first, then follow [Setup](#setup).

## Function

- Switch airplane mode, mobile data, Wi-Fi, Bluetooth and hotspot from your computer.
- One-click rotate: airplane ON, hold, airplane OFF, wait for mobile data, hotspot ON. Data-only rotate also available.
- Finds the phone on your local network, or reaches it from anywhere through an outbound relay ([ntfy.sh](https://ntfy.sh/)). No port forwarding.
- One-tap pairing. No key to copy by hand.
- Connection tools: **Check phone**, **Diagnose** and **Refresh IP**.
- Two interfaces: lightweight tkinter, or PySide6 (downloads about 85 MB the first time).
- Dark theme, live activity log.

## Download

**Desktop client (Windows and Linux)**

[Download from Releases](https://github.com/SandaruEARL/remote_airplane_python_client/releases): Windows `.exe`, Linux `.deb`, `.rpm` and AppImage

Or [run from source](#setup)

**Android app**

Repo: [SandaruEARL/AirplaneRemote](https://github.com/SandaruEARL/AirplaneRemote)

## Setup

### Requirements

- Python 3.9+ (running from source only)
- `python3-tk` on Linux
- Phone with the [AirplaneRemote](https://github.com/SandaruEARL/AirplaneRemote) app installed and its server started
- Phone and computer on the same network, or an internet connection on both for the relay

### 1. Get the client

Download a build from [Releases](https://github.com/SandaruEARL/remote_airplane_python_client/releases), or run it from source:

```bash
git clone https://github.com/SandaruEARL/remote_airplane_python_client.git
cd remote_airplane_python_client
pip install -r requirements.txt
python3 main.py
```

Install as an app:

- Linux: `./install.sh` (needs `python3-tk`)
- Windows: run `install_windows.bat`

### 2. Set up the phone (once)

1. Open the AirplaneRemote app and allow notifications and phone state.
2. Setup tab: turn on the Accessibility service (not needed with root).
3. Optional: save your PIN, password or pattern so the app can unlock the phone.
4. Set the port (default `8765`) and tap **Start server**.

### 3. Pair your computer

1. Tap **Pair a computer** on the phone.
2. Press **Pair with phone** in the client within 120 seconds.

On first start the client asks which interface to use (tkinter or PySide6) and then waits for pairing. You can switch later from the **Connection** page.

## Usage

| Page | What it does |
| --- | --- |
| Rotate IP | One-click rotate of the mobile connection (full or data-only) |
| Manual control | Switch airplane, data, Wi-Fi, Bluetooth and hotspot one by one |
| Connection | Pairing key, phone address and port, **Pair with phone**, **Check phone**, **Diagnose**, **Refresh IP**, interface switch |
| About | Version and credits |

## Security

- **Token.** The pairing key is required on every request to the phone.
- **Pairing window.** Pairing works for 120 seconds, once, after you tap **Pair a computer** on the phone.
- **Relay.** Messages pass through ntfy.sh on a topic built from your token. Keep the token private.
- **Local HTTP is not encrypted.** Use a network you trust, or the relay.
- **Hidden by default.** The pairing key is masked in the client. Use **Show / hide** only when needed, and never share screenshots with the key, phone address or IP visible.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Cannot reach phone on LAN | Same Wi-Fi, right IP and port, server started on the phone. Press **Check phone** or **Diagnose** |
| 401 unauthorized | Wrong token. Pair again |
| Pairing fails | The 120 second window expired. Tap **Pair a computer** on the phone and try again |
| `no root: toggles use Quick Settings and need the screen unlocked` | Normal without root. Keep the phone unlocked or save an unlock method in the app |
| Phone IP shows nothing | Phone has no mobile internet. Press **Refresh IP** after data is back |
| Stuck in airplane mode | Turn it off by hand on the phone |
| `ModuleNotFoundError: tkinter` on Linux | `sudo apt install python3-tk` |
| PySide6 download is slow | It is about 85 MB and only downloaded once. Stay on tkinter if you prefer |

## Interface

<p align="center">
  <img src="docs/screenshots/client_desktop_front.PNG" alt="Airplane Remote desktop client, main screen" width="800"></img>
</p>

<p align="center">
  <img src="docs/screenshots/client_desktop.PNG" alt="Airplane Remote desktop client, Connection page" width="800"></img>
</p>

## Author

Sandaru Earl

## Grateful

- [ntfy.sh](https://ntfy.sh/)
- [PySide6](https://doc.qt.io/qtforpython-6/)
- [Python tkinter](https://docs.python.org/3/library/tkinter.html)
