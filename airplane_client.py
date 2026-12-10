#!/usr/bin/env python3
"""Airplane Remote - desktop client. Talks to the phone through an always-on relay (ntfy.sh)."""
import json, os, uuid, queue, re, socket, subprocess, sys, threading, time, tkinter as tk
from urllib.parse import quote
from urllib.error import HTTPError
from urllib.request import Request, urlopen, build_opener, ProxyHandler

BG, CARD, FG, MUTED = "#0f172a", "#1e293b", "#e2e8f0", "#94a3b8"
ACC, OK, WARN, BAD = "#38bdf8", "#22c55e", "#f59e0b", "#ef4444"
FONT = "Segoe UI" if sys.platform.startswith("win") else "DejaVu Sans"
CFG = os.path.join(os.path.expanduser("~"), ".airplane_remote.json")
CANDIDATES = ["192.168.43.1", "192.168.42.129", "192.168.232.1", "192.168.137.1"]


def load_cfg():
    try:
        with open(CFG) as f:
            return json.load(f)
    except Exception:
        return {}


def gateway():
    try:
        if sys.platform.startswith("win"):
            ps = ("(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | "
                  "Sort-Object RouteMetric | Select-Object -First 1).NextHop")
            out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps],
                                          text=True, creationflags=0x08000000)
            return out.strip()
        out = subprocess.check_output(["ip", "route", "show", "default"], text=True)
        return out.split("via")[1].split()[0]
    except Exception:
        return ""


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""


def candidates():
    seen, out = set(), []
    for ip in [gateway()] + CANDIDATES:
        if ip and ip not in seen:
            seen.add(ip); out.append(ip)
    own = local_ip()
    if own:
        host = own.rsplit(".", 1)[0] + ".1"
        if host not in seen:
            out.insert(0, host)
    return out


LAN = build_opener(ProxyHandler({}))   # never send hotspot traffic through a system proxy


def public_ip():
    try:
        return urlopen("https://api.ipify.org", timeout=8).read().decode().strip()
    except Exception:
        return None


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Airplane Remote")
        self.configure(bg=BG)
        self.geometry("520x780")
        self.minsize(480, 640)
        c = load_cfg()
        self.host = tk.StringVar(value=c.get("host") or gateway())
        self.port = tk.StringVar(value=c.get("port", "8765"))
        self.token = tk.StringVar(value=c.get("token", ""))
        self.delay = tk.StringVar(value=c.get("delay", "6"))
        self.state = {}
        self.busy = False
        self.logq = queue.Queue()
        self.waiters = {}
        self.last_id = None
        self.stream_topic = None
        self.streaming = False
        self.route = None
        self.build()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        threading.Thread(target=self.poll, daemon=True).start()
        threading.Thread(target=self.startup, daemon=True).start()
        self.after(120, self.drain)

    # ---------- UI ----------
    def build(self):
        # log first, packed to the bottom, so it can never be pushed out of the window
        logf = tk.Frame(self, bg=CARD)
        logf.pack(side="bottom", fill="both", expand=True, padx=14, pady=(4, 14))
        sb = tk.Scrollbar(logf)
        sb.pack(side="right", fill="y")
        self.out = tk.Text(logf, height=9, bg="#0b1220", fg=FG, relief="flat", bd=0, yscrollcommand=sb.set,
                           font=("Consolas" if sys.platform.startswith("win") else "monospace", 10),
                           padx=10, pady=8, wrap="word")
        self.out.pack(side="left", fill="both", expand=True)
        sb.config(command=self.out.yview)
        self.out.tag_config("err", foreground=BAD)
        self.out.tag_config("ok", foreground=OK)
        self.out.tag_config("warn", foreground=WARN)
        self.out.tag_config("dim", foreground=MUTED)

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=14, pady=(12, 4))
        tk.Label(head, text="✈  Airplane Remote", bg=BG, fg=FG, font=(FONT, 15, "bold")).pack(side="left")
        self.status = tk.Label(head, text="● checking…", bg=BG, fg=MUTED, font=(FONT, 10))
        self.status.pack(side="right")

        ipc = tk.Frame(self, bg=CARD)
        ipc.pack(fill="x", padx=14, pady=4)
        tk.Label(ipc, text="PHONE MOBILE IP", bg=CARD, fg=MUTED, font=(FONT, 8)).pack(anchor="w", padx=12, pady=(8, 0))
        self.ip_lbl = tk.Label(ipc, text="—", bg=CARD, fg=FG, font=(FONT, 20, "bold"))
        self.ip_lbl.pack(anchor="w", padx=12)
        self.prev_lbl = tk.Label(ipc, text=" ", bg=CARD, fg=MUTED, font=(FONT, 9))
        self.prev_lbl.pack(anchor="w", padx=12, pady=(0, 8))

        rb = tk.Frame(self, bg=BG)
        rb.pack(fill="x", padx=14, pady=(4, 4))
        rb.columnconfigure(0, weight=1)
        rb.columnconfigure(1, weight=1)
        self.rot = tk.Button(rb, text="ROTATE (AIRPLANE)", command=lambda: self.spawn(self.rotate, "airplane"),
                             bg=ACC, fg=BG, activebackground="#7dd3fc", activeforeground=BG,
                             relief="flat", bd=0, font=(FONT, 11, "bold"), cursor="hand2")
        self.rot.grid(row=0, column=0, sticky="we", padx=(0, 3), ipady=8)
        self.rot2 = tk.Button(rb, text="ROTATE (DATA)", command=lambda: self.spawn(self.rotate, "data"),
                              bg="#a78bfa", fg=BG, activebackground="#c4b5fd", activeforeground=BG,
                              relief="flat", bd=0, font=(FONT, 11, "bold"), cursor="hand2")
        self.rot2.grid(row=0, column=1, sticky="we", padx=(3, 0), ipady=8)

        for key, name in (("airplane", "Airplane"), ("wifi", "Wi-Fi"), ("bluetooth", "Bluetooth"), ("data", "Mobile data"), ("hotspot", "Hotspot")):
            card = tk.Frame(self, bg=CARD)
            card.pack(fill="x", padx=14, pady=2)
            tk.Label(card, text=name, bg=CARD, fg=FG, font=(FONT, 10, "bold"), width=11, anchor="w").pack(
                side="left", padx=(12, 4), pady=6)
            lbl = tk.Label(card, text="● …", bg=CARD, fg=MUTED, font=(FONT, 10, "bold"), anchor="w")
            lbl.pack(side="left", fill="x", expand=True)
            setattr(self, f"st_{key}", lbl)
            for txt, on in (("OFF", False), ("ON", True)):
                tk.Button(card, text=txt, command=lambda k=key, v=on: self.spawn(self.set_state, k, v),
                          bg=OK if on else BAD, fg=BG, relief="flat", bd=0, width=5,
                          font=(FONT, 9, "bold"), cursor="hand2").pack(side="right", padx=(0, 6), pady=6, ipady=2)

        st = tk.Frame(self, bg=CARD)
        st.pack(fill="x", padx=14, pady=(4, 0))
        st.columnconfigure(1, weight=1)
        for i, (lbl, var) in enumerate([("Pairing key", self.token), ("Off-time (s)", self.delay)]):
            tk.Label(st, text=lbl, bg=CARD, fg=MUTED, font=(FONT, 9)).grid(
                row=i, column=0, sticky="w", padx=(12, 8), pady=4)
            tk.Entry(st, textvariable=var, bg=BG, fg=FG, insertbackground=FG, relief="flat",
                     font=(FONT, 10)).grid(row=i, column=1, sticky="we", padx=(0, 12), ipady=4)
        bar = tk.Frame(st, bg=CARD)
        bar.grid(row=2, column=0, columnspan=2, sticky="we", padx=12, pady=(4, 10))
        for i, (t, fn) in enumerate([("Check phone", self.find_phone), ("Diagnose", self.diagnose),
                                     ("Refresh IP", self.refresh_ip), ("Clear log", self.clear_log)]):
            tk.Button(bar, text=t, command=(lambda fn=fn: self.spawn(fn)) if fn != self.clear_log else fn,
                      bg=BG, fg=FG, activebackground="#334155", activeforeground=FG, relief="flat", bd=0,
                      font=(FONT, 9), cursor="hand2").grid(row=0, column=i, sticky="we", padx=(0 if i == 0 else 4, 0), ipady=5)
            bar.columnconfigure(i, weight=1)
        self.log("ready - paste the pairing key from the phone app, then press Check phone")

    def clear_log(self):
        self.out.delete("1.0", "end")

    # ---------- plumbing ----------
    def log(self, s):
        self.logq.put(f"{time.strftime('%H:%M:%S')}  {s}")

    def drain(self):
        while not self.logq.empty():
            line = self.logq.get()
            low = line.lower()
            tag = ("err" if any(w in low for w in ("fail", "error", "offline", "unreach", "timed out"))
                   else "ok" if any(w in low for w in (" ok", "online", "changed", "back", "done"))
                   else "warn" if "same" in low or "no root" in low else "")
            self.out.insert("end", line + "\n", tag)
            self.out.see("end")
        self.after(150, self.drain)

    def set_status(self, text, color):
        self.after(0, lambda: self.status.configure(text="● " + text, fg=color))

    def set_busy(self, b):
        self.busy = b
        def upd():
            self.rot.configure(text="WORKING…" if b else "ROTATE (AIRPLANE)",
                               state="disabled" if b else "normal", bg="#475569" if b else ACC)
            self.rot2.configure(text="WORKING…" if b else "ROTATE (DATA)",
                                state="disabled" if b else "normal", bg="#475569" if b else "#a78bfa")
        self.after(0, upd)

    def save(self):
        try:
            with open(CFG, "w") as f:
                json.dump({"host": self.host.get(), "port": self.port.get(),
                           "token": self.token.get(), "delay": self.delay.get()}, f)
        except Exception:
            pass

    def on_close(self):
        self.save()
        self.destroy()

    def spawn(self, fn, *args):
        self.save()

        def run():
            try:
                fn(*args)
            except Exception as e:
                self.log(f"error: {e}")
        threading.Thread(target=run, daemon=True).start()

    # one persistent stream for ALL replies (no per-command connections, no rate-limit spam)
    def stream(self):
        while True:
            tok = self.token.get().strip()
            if not tok:
                time.sleep(1)
                continue
            topic = "ar" + tok
            since = self.last_id if (self.last_id and self.stream_topic == topic) else "1m"
            self.stream_topic = topic
            try:
                with urlopen(f"https://ntfy.sh/{topic}-r/json?since={since}", timeout=70) as r:   # ntfy keepalive is ~45s
                    for line in r:
                        if "ar" + self.token.get().strip() != topic:
                            break
                        try:
                            j = json.loads(line)
                        except Exception:
                            continue
                        if j.get("event") != "message":
                            continue
                        self.last_id = j.get("id") or self.last_id
                        rid, _, body = j.get("message", "").partition("|")
                        q = self.waiters.get(rid)
                        if q is not None:
                            q.put(body)
            except Exception as e:
                time.sleep(60 if "429" in str(e) else 5)

    def send(self, path):
        """POST a command. Returns (rid, queue); replies for that rid arrive on the queue."""
        topic = "ar" + self.token.get().strip()
        if not self.streaming:   # listen to the relay only once it is actually needed
            self.streaming = True
            threading.Thread(target=self.stream, daemon=True).start()
        t0 = time.time()
        while self.stream_topic != topic and time.time() - t0 < 25:   # key changed: let the stream follow
            time.sleep(0.3)
        rid = uuid.uuid4().hex[:8]
        q = queue.Queue()
        self.waiters[rid] = q
        try:
            urlopen(Request(f"https://ntfy.sh/{topic}-c", data=f"{rid}|{path}".encode(),
                            method="POST"), timeout=10).read()
        except Exception as e:
            self.waiters.pop(rid, None)
            if "429" in str(e):
                raise RuntimeError("ntfy.sh rate limit (429) - wait a minute")
            raise RuntimeError(f"cannot reach ntfy.sh: {e}")
        return rid, q

    # ---------- direct link over the hotspot (no quota) ----------
    def direct(self, host, path, timeout):
        req = Request(f"http://{host}:{self.port.get()}{path}", headers={"X-Token": self.token.get().strip()})
        try:
            with LAN.open(req, timeout=timeout) as r:
                return json.loads(r.read())
        except HTTPError as e:
            return {"error": "wrong pairing key" if e.code == 401 else f"phone replied HTTP {e.code}"}

    def find_direct(self):
        for host in dict.fromkeys([self.host.get()] + candidates() if not self.route else [self.route]):
            if not host:
                continue
            try:
                r = self.direct(host, "/ping", 2)
            except Exception:
                continue
            if r.get("ok") or r.get("error") == "wrong pairing key":
                if self.route != host:
                    self.log(f"direct link: {host}")
                self.route = host
                self.host.set(host)
                return host
        if self.route:   # cached address stopped answering: search everything again
            self.route = None
            return self.find_direct()
        return None

    def call(self, path, timeout=45, relay=True):
        """Direct over the hotspot first; the ntfy relay only if the phone cannot be found locally."""
        host = self.find_direct()
        if host:
            try:
                return self.direct(host, path, timeout)
            except Exception as e:      # may already have reached the phone: do not resend
                return {"error": f"direct link dropped: {e}"}
        if not relay:
            return {"error": "no direct link"}
        self.log(f"no direct link, using relay for {path.split('?')[0]}")
        try:
            rid, q = self.send(path)
        except Exception as e:
            return {"error": str(e)}
        try:
            return json.loads(q.get(timeout=timeout))
        except queue.Empty:
            return {"error": "phone offline (no reply)"}
        except Exception as e:
            return {"error": str(e)}
        finally:
            self.waiters.pop(rid, None)

    def discover(self):
        r = self.call("/ping", timeout=20)
        return "relay" if r.get("ok") else None

    def phone_ip(self):
        return self.call("/ip", timeout=20).get("ip")

    # ---------- actions ----------
    def startup(self):
        self.test()
        self.refresh_ip()

    def poll(self):
        while True:
            if not self.busy:
                r = self.call("/state", timeout=10, relay=False)
                if "error" not in r:
                    self.apply_state(r)
                    self.set_status("connected", OK)
                else:
                    self.set_status("no direct link", WARN)
            time.sleep(10)

    def apply_state(self, s):
        self.state = s
        mode = "root" if s.get("root") else ("accessibility" if s.get("accessibility") else "no backend")
        self.after(0, lambda: [
            getattr(self, f"st_{k}").configure(
                text="● ON" if s.get(k) else "● OFF",
                fg=OK if s.get(k) else MUTED)
            for k in ("airplane", "data", "hotspot", "wifi", "bluetooth")
        ])

    def test(self):
        r = self.call("/state")
        if "error" in r:
            self.set_status("phone unreachable", BAD)
            self.log(f"test failed: {r['error']}")
            return
        self.apply_state(r)
        if r.get("root"):
            self.set_status("connected · root", OK)
        elif r.get("accessibility"):
            self.set_status("connected · a11y", WARN)
            self.log("no root on phone: toggles use Quick Settings and need the screen unlocked")
        else:
            self.set_status("enable accessibility on phone", WARN)

    def find_phone(self):
        self.log("phone online" if self.discover() else "phone offline (check key / service running)")

    def refresh_ip(self):
        ip = self.phone_ip()
        self.after(0, lambda: self.ip_lbl.configure(text=ip or "no internet"))
        self.log(f"phone IP: {ip}")

    def diagnose(self):
        r = self.call("/dump")
        if "error" in r:
            self.log(f"diagnose failed: {r['error']}")
            return
        self.log("QS labels: " + ("; ".join(r.get("seen", [])) or "NOTHING"))

    def set_state(self, key, on):
        self.log(f"{key} -> {'ON' if on else 'OFF'}: sending…")
        self.set_status("sending…", WARN)
        r = self.call(f"/set?what={key}&on={1 if on else 0}")
        if "error" in r:
            self.log(f"{key} -> {'ON' if on else 'OFF'}: error: {r['error']}")
            self.set_status("no phone", BAD)
            return
        self.log(f"{key} -> {'ON' if on else 'OFF'}: {'ok' if r.get('ok') else 'failed (phone did not reach that state)'}")
        self.set_status("connected", OK)
        if isinstance(r.get("state"), dict):
            self.apply_state(r["state"])

    def reconnect(self, deadline):
        """Relay link: keep pinging until the phone answers again."""
        while time.time() < deadline:
            if self.discover():
                self.log("phone back online")
                return True
            time.sleep(2)
        return None

    def rotate(self, mode="airplane"):
        self.set_busy(True)
        try:
            d = int(self.delay.get() or 5)
            old = self.phone_ip()
            self.after(0, lambda: self.prev_lbl.configure(text=f"Before: {old}", fg=MUTED))
            self.log(f"rotating via {mode} (before: {old})")
            if self.find_direct():
                if self.rotate_direct(d, mode):
                    self.measure(old)
                return
            try:
                rid, q = self.send(f"/rotate?delay={d}&mode={mode}&hotspot=1")
            except Exception as e:
                self.log(f"rotate failed: {e}")
                self.set_status("phone unreachable", BAD)
                return
            # ack + final report can arrive in any order: wait for the one that says done
            end = time.time() + 60 + d + 240
            got_ack = False
            reported = False
            while time.time() < end:
                try:
                    m = json.loads(q.get(timeout=5))
                except queue.Empty:
                    if not got_ack and time.time() > end - (d + 240):
                        self.log("rotate failed: phone offline (no reply)")
                        self.set_status("phone unreachable", BAD)
                        self.waiters.pop(rid, None)
                        return
                    continue
                except Exception:
                    continue
                if m.get("done"):
                    for ln in reversed(str(m.get("job", "")).splitlines()):
                        if ln.strip():
                            self.log("phone: " + ln)
                    reported = True
                    break
                if m.get("started"):
                    got_ack = True
                    self.after(0, lambda: self.ip_lbl.configure(text="…"))
                    self.log("phone started; it runs the whole cycle itself and reports when done")
            self.waiters.pop(rid, None)
            if not reported:
                self.log("phone did not report back in time (hotspot may still be off - check the phone)")
            self.measure(old)
        finally:
            self.set_busy(False)

    def rotate_direct(self, d, mode):
        r = self.call(f"/rotate?delay={d}&mode={mode}&hotspot=1", timeout=15, relay=False)
        if not r.get("started"):
            self.log(f"rotate failed: {r.get('error') or 'phone is already rotating'}")
            return False
        self.log("phone started; waiting for the hotspot to come back")
        end = time.time() + d + 300
        time.sleep(d)
        while time.time() < end:
            s = self.call("/state", timeout=5, relay=False)
            if "error" not in s and not s.get("rotating"):
                for ln in str(s.get("job", "")).splitlines():
                    if ln.strip():
                        self.log("phone: " + ln)
                self.apply_state(s)
                return True
            time.sleep(3)
        self.log("phone did not come back in time - check the hotspot")
        return False

    def measure(self, old):
            self.log("measuring mobile IP")
            time.sleep(4)
            for _ in range(12):
                new = self.phone_ip()
                if new:
                    changed = new != old
                    self.after(0, lambda: (
                        self.ip_lbl.configure(text=new),
                        self.prev_lbl.configure(
                            text=f"Before: {old}   ·   " + ("CHANGED" if changed else "same IP"),
                            fg=OK if changed else WARN)))
                    self.log(f"after: {new} ({'changed' if changed else 'same'})")
                    return
                time.sleep(5)
            self.log("no mobile internet yet after rotation")


if __name__ == "__main__":
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    App().mainloop()
