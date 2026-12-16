"""Connects view intents to services; runs blocking work off the UI thread."""
import logging, threading, time
from services.phone import PhoneClient
from services.rotation import RotationService


class Controller:
    def __init__(self, model, view):
        self.m, self.view = model, view
        self.phone = PhoneClient(model.settings, model.log, model.host_found.emit)
        self.rotation = RotationService(self.phone, _Events(model))
        view.rotate_requested.connect(self.rotate)
        view.radio_requested.connect(self.set_radio)
        view.action_requested.connect(lambda name: self.spawn(getattr(self, name)))

    def start(self):
        self.spawn(self.startup)
        threading.Thread(target=self.poll, daemon=True).start()

    def spawn(self, fn, *args):
        self.m.settings.save()

        def run():
            try:
                fn(*args)
            except Exception as e:
                logging.exception("task failed")
                self.m.log(f"error: {e}")
        threading.Thread(target=run, daemon=True).start()

    def startup(self):
        if not self.m.settings.token.strip():
            self.m.status.emit("Not paired", "warn")
            self.m.log("not paired: press 'Pair with phone', then tap 'Pair a computer' on the phone")
            self.m.needs_pairing.emit()
            return
        self.test()
        self.refresh_ip()

    def poll(self):
        while True:
            if not self.m.is_busy and self.m.settings.token.strip():
                try:
                    r = self.phone.call("/state", timeout=10, relay=False)
                    if "error" in r:
                        self.m.status.emit("No direct link", "warn")
                    else:
                        self.m.set_state(r)
                        self.m.status.emit("Connected", "ok")
                except Exception:
                    logging.exception("poll failed")
            time.sleep(10)

    def test(self):
        r = self.phone.call("/state")
        if "error" in r:
            self.m.status.emit("Phone unreachable", "bad")
            self.m.log(f"test failed: {r['error']}")
            return
        self.m.set_state(r)
        if r.get("root"):
            self.m.status.emit("Connected · root", "ok")
        elif r.get("accessibility"):
            self.m.status.emit("Connected · a11y", "warn")
            self.m.log("no root: toggles use Quick Settings and need the screen unlocked")
        else:
            self.m.status.emit("Enable accessibility", "warn")

    def pair(self):
        self.m.log("pairing: tap 'Pair a computer' in the phone app")
        found = self.phone.pair()
        if not found:
            self.m.log("pairing timed out - tap 'Pair a computer', then press Pair again")
            return
        s = self.m.settings
        s.host, s.port, s.token = found
        s.save()
        self.m.paired.emit(*found)
        self.m.log(f"paired with {found[0]}")
        self.test()
        self.refresh_ip()

    def find_phone(self):
        ok = self.phone.call("/ping", timeout=20).get("ok")
        self.m.log("phone online" if ok else "phone offline (check key / service running)")

    def refresh_ip(self):
        ip = self.phone.ip()
        self.m.ip.emit(ip or "no internet")
        self.m.log(f"phone IP: {ip}")

    def diagnose(self):
        r = self.phone.call("/dump")
        if "error" in r:
            self.m.log(f"diagnose failed: {r['error']}")
        else:
            self.m.log("QS labels: " + ("; ".join(r.get("seen", [])) or "NOTHING"))

    def rotate(self, mode):
        if self.m.is_busy:
            return
        self.m.set_busy(True)
        delay = int(self.m.settings.delay or 5)

        def job():
            try:
                self.rotation.rotate(delay, mode)
            finally:
                self.m.set_busy(False)
        self.spawn(job)

    def set_radio(self, key, on):
        self.m.pending.add(key)
        self.spawn(self._set_radio, key, on)

    def _set_radio(self, key, on):
        label = f"{key} -> {'ON' if on else 'OFF'}"
        self.m.log(f"{label}: sending…")
        try:
            r = self.phone.call(f"/set?what={key}&on={int(on)}")
        except Exception as e:
            r = {"error": str(e)}
        finally:
            self.m.pending.discard(key)
        if "error" in r:
            self.m.log(f"{label}: error: {r['error']}")
            self.m.status.emit("No phone", "bad")
        else:
            self.m.log(f"{label}: {'ok' if r.get('ok') else 'failed (phone did not reach that state)'}")
            self.m.status.emit("Connected", "ok")
        state = r.get("state")
        self.m.set_state(state if isinstance(state, dict) else self.m.state)


class _Events:
    """The slice of the model that RotationService is allowed to use."""
    def __init__(self, m):
        self.log, self.set_state = m.log, m.set_state
        self.before, self.ip, self.result, self.status = m.before, m.ip, m.result, m.status
