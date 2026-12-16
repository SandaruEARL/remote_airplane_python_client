"""Business logic for one rotate cycle. Reports through the callbacks in `events`."""
import json, queue, time


class RotationService:
    def __init__(self, phone, events):
        self.phone, self.ev = phone, events

    def _job(self, job):
        for line in str(job).splitlines():
            if line.strip():
                self.ev.log("phone: " + line)

    def rotate(self, delay, mode):
        old = self.phone.ip()
        self.ev.before.emit(old or "—")
        self.ev.log(f"rotating via {mode} (before: {old})")
        path = f"/rotate?delay={delay}&mode={mode}&hotspot=1"
        ok = self._direct(path, delay) if self.phone.find_direct() else self._relay(path, delay)
        if ok:
            self._measure(old)

    def _direct(self, path, delay):
        r = self.phone.call(path, timeout=15, relay=False)
        if not r.get("started"):
            self.ev.log(f"rotate failed: {r.get('error') or 'phone is already rotating'}")
            return False
        self.ev.log("phone started; waiting for the hotspot to come back")
        end = time.time() + delay + 300
        time.sleep(delay)
        while time.time() < end:
            s = self.phone.call("/state", timeout=5, relay=False)
            if "error" not in s and not s.get("rotating"):
                self._job(s.get("job", ""))
                self.ev.set_state(s)
                return True
            time.sleep(3)
        self.ev.log("phone did not come back in time - check the hotspot")
        return False

    def _relay(self, path, delay):
        try:
            rid, q = self.phone.relay.send(path)
        except Exception as e:
            self.ev.log(f"rotate failed: {e}")
            self.ev.status.emit("Phone unreachable", "bad")
            return False
        start, acked = time.time(), False
        try:
            while time.time() < start + delay + 300:
                try:
                    m = json.loads(q.get(timeout=5))
                except queue.Empty:
                    if not acked and time.time() > start + 60:
                        self.ev.log("rotate failed: phone offline (no reply)")
                        self.ev.status.emit("Phone unreachable", "bad")
                        return False
                    continue
                except ValueError:
                    continue
                if m.get("done"):
                    self._job(m.get("job", ""))
                    return True
                if m.get("started"):
                    acked = True
                    self.ev.ip.emit("…")
                    self.ev.log("phone started; it reports when done")
            self.ev.log("phone did not report back in time - check the hotspot")
            return True
        finally:
            self.phone.relay.done(rid)

    def _measure(self, old):
        self.ev.log("measuring mobile IP")
        time.sleep(4)
        for _ in range(12):
            new = self.phone.ip()
            if new:
                changed = new != old
                self.ev.ip.emit(new)
                self.ev.result.emit("IP changed" if changed else "Same IP", "ok" if changed else "warn")
                self.ev.log(f"after: {new} ({'changed' if changed else 'same'})")
                return
            time.sleep(5)
        self.ev.log("no mobile internet yet after rotation")
