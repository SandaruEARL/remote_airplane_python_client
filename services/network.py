"""Finding the phone's candidate addresses."""
import socket, subprocess, sys

CANDIDATES = ["192.168.43.1", "192.168.42.129", "192.168.232.1", "192.168.137.1"]


def gateway():
    try:
        if sys.platform.startswith("win"):
            ps = ("(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | "
                  "Sort-Object RouteMetric | Select-Object -First 1).NextHop")
            return subprocess.check_output(["powershell", "-NoProfile", "-Command", ps],
                                           text=True, creationflags=0x08000000).strip()
        out = subprocess.check_output(["ip", "route", "show", "default"], text=True)
        return out.split("via")[1].split()[0]
    except Exception:
        return ""


def candidates():
    found = [gateway()] + CANDIDATES
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            found.insert(0, s.getsockname()[0].rsplit(".", 1)[0] + ".1")
    except OSError:
        pass
    return [h for h in dict.fromkeys(found) if h]
