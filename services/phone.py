"""Transport: direct HTTP over the hotspot, ntfy.sh relay as fallback. No Qt in here."""
import json, queue, threading, time, uuid
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener, urlopen
from .network import candidates

LAN = build_opener(ProxyHandler({}))   # never send hotspot traffic through a system proxy


class Relay:
    def __init__(self, settings):
        self.settings, self.waiters = settings, {}
        self.last_id = self.topic = None
        self.started = False

    def _topic(self):
        return "ar" + self.settings.token.strip()

    def _stream(self):
        while True:
            if not self.settings.token.strip():
                time.sleep(1)
                continue
            topic = self._topic()
            since = self.last_id if (self.last_id and self.topic == topic) else "1m"
            self.topic = topic
            try:
                with urlopen(f"https://ntfy.sh/{topic}-r/json?since={since}", timeout=70) as r:
                    for line in r:
                        if self._topic() != topic:
                            break
                        try:
                            j = json.loads(line)
                        except ValueError:
                            continue
                        if j.get("event") != "message":
                            continue
                        self.last_id = j.get("id") or self.last_id
                        rid, _, body = j.get("message", "").partition("|")
                        if rid in self.waiters:
                            self.waiters[rid].put(body)
            except Exception as e:
                time.sleep(60 if "429" in str(e) else 5)

    def send(self, path):
        topic = self._topic()
        if not self.started:
            self.started = True
            threading.Thread(target=self._stream, daemon=True).start()
        t0 = time.time()
        while self.topic != topic and time.time() - t0 < 25:
            time.sleep(0.3)
        rid = uuid.uuid4().hex[:8]
        self.waiters[rid] = q = queue.Queue()
        try:
            urlopen(Request(f"https://ntfy.sh/{topic}-c", data=f"{rid}|{path}".encode(),
                            method="POST"), timeout=10).read()
        except Exception as e:
            self.waiters.pop(rid, None)
            if "429" in str(e):
                raise RuntimeError("ntfy.sh rate limit (429) - wait a minute")
            raise RuntimeError(f"cannot reach ntfy.sh: {e}")
        return rid, q

    def done(self, rid):
        self.waiters.pop(rid, None)


class PhoneClient:
    def __init__(self, settings, log, on_host):
        self.settings, self.log, self.on_host = settings, log, on_host
        self.relay, self.route = Relay(settings), None

    def direct(self, host, path, timeout):
        req = Request(f"http://{host}:{self.settings.port}{path}",
                      headers={"X-Token": self.settings.token.strip()})
        try:
            with LAN.open(req, timeout=timeout) as r:
                return json.loads(r.read())
        except HTTPError as e:
            return {"error": "wrong pairing key" if e.code == 401 else f"phone replied HTTP {e.code}"}

    def find_direct(self):
        hosts = [self.route] if self.route else dict.fromkeys([self.settings.host] + candidates())
        for host in filter(None, hosts):
            try:
                r = self.direct(host, "/ping", 2)
            except Exception:
                continue
            if r.get("ok") or r.get("error") == "wrong pairing key":
                if self.route != host:
                    self.log(f"direct link: {host}")
                self.route = self.settings.host = host
                self.on_host(host)
                return host
        if self.route:          # cached address stopped answering: search again
            self.route = None
            return self.find_direct()
        return None

    def call(self, path, timeout=45, relay=True):
        host = self.find_direct()
        if host:
            try:
                return self.direct(host, path, timeout)
            except Exception as e:      # may have reached the phone: do not resend
                return {"error": f"direct link dropped: {e}"}
        if not relay:
            return {"error": "no direct link"}
        self.log(f"no direct link, using relay for {path.split('?')[0]}")
        rid = None
        try:
            rid, q = self.relay.send(path)
            return json.loads(q.get(timeout=timeout))
        except queue.Empty:
            return {"error": "phone offline (no reply)"}
        except Exception as e:
            return {"error": str(e)}
        finally:
            self.relay.done(rid)

    def ip(self):
        return self.call("/ip", timeout=20).get("ip")

    def pair(self):
        """Poll /pair for 150 s. Returns (host, port, token) or None."""
        ports = list(dict.fromkeys([self.settings.port or "8765", "8765"]))
        end, warned = time.time() + 150, False
        while time.time() < end:
            for host in dict.fromkeys([self.settings.host] + candidates()):
                for port in ports if host else []:
                    try:
                        with LAN.open(f"http://{host}:{port}/pair", timeout=2) as r:
                            j = json.loads(r.read())
                    except HTTPError as e:
                        if e.code == 401 and not warned:
                            warned = True
                            self.log(f"phone found at {host}:{port}, waiting for 'Pair a computer'")
                        continue
                    except Exception:
                        continue
                    if j.get("token"):
                        self.route = None
                        return host, str(j.get("port", port)), j["token"]
            time.sleep(1.5)
        return None
