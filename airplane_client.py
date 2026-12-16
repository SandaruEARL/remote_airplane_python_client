#!/usr/bin/env python3
"""Airplane Remote - desktop client. Talks to the phone over the hotspot, ntfy.sh relay as fallback."""
import json, os, uuid, queue, socket, subprocess, sys, threading, time
import tkinter as tk
from tkinter import ttk, font as tkfont
from urllib.error import HTTPError
from urllib.request import Request, urlopen, build_opener, ProxyHandler

# ---------- palette: blue + white (light) / black + light blue (dark) ----------
LIGHT = dict(bg="#F3F6FB", side="#E8EEF8", surface="#FFFFFF", raised="#EDF2FA", line="#D0DAEA",
             text="#101828", muted="#5B6B84", accent="#1F5FD6", on_accent="#FFFFFF",
             tonal="#D9E6FF", on_tonal="#0A2559", disabled="#E0E7F2", on_disabled="#98A5BB",
             ok="#1B7F4B", warn="#8A5A00", bad="#BA1A1A", log_bg="#FAFCFF")
DARK = dict(bg="#000000", side="#08090B", surface="#0F1013", raised="#1A1C21", line="#2A2D34",
            text="#EAF2FF", muted="#8FA3BF", accent="#8EC5FF", on_accent="#001A33",
            tonal="#12263F", on_tonal="#CFE6FF", disabled="#1A1C21", on_disabled="#5A6578",
            ok="#6FD39A", warn="#FFC857", bad="#FF8A80", log_bg="#050507")
OK, WARN, BAD, MUTED = "ok", "warn", "bad", "muted"     # semantic status levels, resolved through the palette

RADIOS = (("airplane", "Airplane mode"), ("wifi", "Wi-Fi"), ("bluetooth", "Bluetooth"),
          ("data", "Mobile data"), ("hotspot", "Hotspot"))
ROT_AIR, ROT_DATA = "Rotate with airplane", "Rotate with mobile data"
PAGES = (("rotate", "Rotate IP"), ("manual", "Manual control"), ("conn", "Connection"), ("about", "About"))

CFG = os.path.join(os.path.expanduser("~"), ".airplane_remote.json")
CANDIDATES = ["192.168.43.1", "192.168.42.129", "192.168.232.1", "192.168.137.1"]


def system_theme():
    """'light' or 'dark', following the OS. Override with AIRPLANE_REMOTE_THEME=light|dark."""
    forced = os.environ.get("AIRPLANE_REMOTE_THEME", "").lower()
    if forced in ("light", "dark"):
        return forced
    try:
        if sys.platform.startswith("win"):
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] else "dark"
        if sys.platform == "darwin":
            out = subprocess.run(["defaults", "read", "-g", "AppleInterfaceStyle"],
                                 capture_output=True, text=True).stdout
            return "dark" if "Dark" in out else "light"
        out = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                             capture_output=True, text=True).stdout
        return "dark" if "dark" in out else "light"
    except Exception:
        return "light"


def mix(a, b, t):
    """Blend colour a towards b by t (hover / pressed state layer)."""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


def first_available(families, wanted, fallback):
    return next((f for f in wanted if f in families), fallback)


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


class Dot(tk.Canvas):
    """Small round status indicator."""

    def __init__(self, master, bg, size):
        super().__init__(master, width=size, height=size, bg=bg, bd=0, highlightthickness=0)
        self.oval = self.create_oval(1, 1, size - 1, size - 1, outline="", fill=bg)

    def set(self, color):
        self.itemconfigure(self.oval, fill=color)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Airplane Remote")
        self.theme_pref = load_cfg().get("theme", "auto")
        mode = system_theme() if self.theme_pref == "auto" else self.theme_pref
        self.pal = DARK if mode == "dark" else LIGHT
        self.configure(bg=self.pal["bg"])
        self.geometry(f"{self.dp(1000)}x{self.dp(720)}")
        self.minsize(self.dp(880), self.dp(680))
        c = load_cfg()
        self.host = tk.StringVar(value=c.get("host") or gateway())
        self.port = tk.StringVar(value=c.get("port", "8765"))
        self.token = tk.StringVar(value=c.get("token", ""))
        self.delay = tk.StringVar(value=c.get("delay", "6"))
        self.phone_state = {}
        self.pending = set()          # manual commands in flight; polling must not overwrite their row
        self.busy = False
        self.logq = queue.Queue()
        self.waiters = {}
        self.last_id = None
        self.stream_topic = None
        self.streaming = False
        self.route = None
        self.build()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.bind("<F5>", lambda e: self.spawn(self.refresh_ip))
        self.bind("<Control-l>", lambda e: self.clear_log())
        for i, (name, _) in enumerate(PAGES, 1):
            self.bind(f"<Control-Key-{i}>", lambda e, n=name: self.go(n))
        threading.Thread(target=self.poll, daemon=True).start()
        threading.Thread(target=self.startup, daemon=True).start()
        self.after(120, self.drain)

    # ---------- theme ----------
    def dp(self, v):
        """Density-independent pixels: 1 dp == 1 px at 96 dpi, scales with the OS display scaling."""
        return round(v * float(self.tk.call("tk", "scaling")) * 72 / 96)

    def color(self, level):
        return self.pal[{OK: "ok", WARN: "warn", BAD: "bad", MUTED: "muted"}[level]]

    def setup_style(self):
        p, dp = self.pal, self.dp
        st = self.style = ttk.Style(self)
        st.theme_use("clam")
        fams = set(tkfont.families())
        sans = first_available(fams, ("Inter", "Segoe UI", "SF Pro Text", "Helvetica Neue", "Roboto",
                                      "Noto Sans", "DejaVu Sans"), "Helvetica")
        self.mono = first_available(fams, ("JetBrains Mono", "Cascadia Mono", "Consolas", "Menlo",
                                           "Roboto Mono", "DejaVu Sans Mono"), "Courier")
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
            tkfont.nametofont(name).configure(family=sans, size=10)
        body, bold, label = (sans, 10), (sans, 10, "bold"), (sans, 10, "bold")

        st.configure(".", background=p["surface"], foreground=p["text"], font=body, bordercolor=p["line"],
                     focuscolor=p["accent"])
        for fr, bg in (("App", "bg"), ("Surface", "surface"), ("Side", "side")):
            st.configure(f"{fr}.TFrame", background=p[bg])
            st.configure(f"{fr}.TLabel", background=p[bg])
            st.configure(f"Muted.{fr}.TLabel", foreground=p["muted"])
            st.configure(f"Bold.{fr}.TLabel", font=bold)
            st.configure(f"H2.{fr}.TLabel", font=(sans, 11, "bold"))
            st.configure(f"Overline.{fr}.TLabel", foreground=p["muted"], font=(sans, 8, "bold"))
        st.configure("Title.App.TLabel", font=(sans, 20, "bold"))
        st.configure("Brand.Side.TLabel", font=(sans, 14, "bold"))
        st.configure("IP.Surface.TLabel", font=(self.mono, 30, "bold"))
        st.configure("Mono.Surface.TLabel", font=(self.mono, 14))
        st.configure("Result.Surface.TLabel", font=(sans, 9, "bold"))

        def button(name, bg, fg, border=None, anchor="center", pad=(16, 8)):
            border = border or bg
            st.configure(name, background=bg, foreground=fg, bordercolor=border, lightcolor=bg, darkcolor=bg,
                         focuscolor=fg, focusthickness=1, relief="solid", borderwidth=1, anchor=anchor,
                         padding=(dp(pad[0]), dp(pad[1])), font=label)
            hover, press = mix(bg, fg, .08), mix(bg, fg, .14)
            layers = [("disabled", p["disabled"]), ("pressed", press), ("active", hover)]
            st.map(name, background=layers, lightcolor=layers, darkcolor=layers,
                   foreground=[("disabled", p["on_disabled"])],
                   bordercolor=[("disabled", p["disabled"])] + (layers[1:] if border == bg else []))

        button("Primary.TButton", p["accent"], p["on_accent"], pad=(18, 10))
        button("Tonal.TButton", p["tonal"], p["on_tonal"])
        button("Outlined.TButton", p["surface"], p["text"], border=p["line"])
        button("Text.TButton", p["surface"], p["accent"])
        button("Nav.TButton", p["side"], p["muted"], anchor="w", pad=(16, 10))
        button("NavSel.TButton", p["raised"], p["accent"], anchor="w", pad=(16, 10))
        button("TextApp.TButton", p["bg"], p["accent"], pad=(10, 4))

        for name in ("TEntry", "TSpinbox"):
            st.configure(name, fieldbackground=p["raised"], foreground=p["text"], insertcolor=p["text"],
                         bordercolor=p["line"], lightcolor=p["line"], darkcolor=p["line"],
                         selectbackground=p["tonal"], selectforeground=p["on_tonal"], padding=dp(6),
                         background=p["raised"], arrowcolor=p["muted"])
            focus = [("focus", p["accent"])]
            st.map(name, bordercolor=focus, lightcolor=focus, darkcolor=focus)
        st.configure("Vertical.TScrollbar", background=p["raised"], troughcolor=p["log_bg"],
                     bordercolor=p["log_bg"], lightcolor=p["raised"], darkcolor=p["raised"],
                     arrowcolor=p["muted"], relief="flat")
        st.configure("Accent.Horizontal.TProgressbar", troughcolor=p["raised"], background=p["accent"],
                     bordercolor=p["raised"], lightcolor=p["accent"], darkcolor=p["accent"], thickness=dp(4))

    # ---------- UI building blocks ----------
    def card(self, parent, accent=False, pad=16):
        """Bordered panel on the surface colour; returns (outer, inner). Grid or pack `outer`."""
        p, dp = self.pal, self.dp
        outer = tk.Frame(parent, bg=p["surface"], highlightthickness=1, highlightbackground=p["line"],
                         highlightcolor=p["line"])
        if accent:
            tk.Frame(outer, width=dp(4), bg=p["accent"]).pack(side="left", fill="y")
        inner = ttk.Frame(outer, style="Surface.TFrame", padding=dp(pad))
        inner.pack(side="left", fill="both", expand=True)
        return outer, inner

    def header(self, parent, title, sub):
        h = ttk.Frame(parent, style="App.TFrame")
        h.grid(row=0, column=0, columnspan=5, sticky="we", pady=(0, self.dp(18)))
        ttk.Label(h, text=title, style="Title.App.TLabel").pack(anchor="w")
        ttk.Label(h, text=sub, style="Muted.App.TLabel").pack(anchor="w", pady=(self.dp(2), 0))

    @staticmethod
    def autowrap(label):
        label.bind("<Configure>", lambda e: label.configure(wraplength=max(e.width - 4, 50)))

    def build(self):
        p, dp = self.pal, self.dp
        self.setup_style()
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.build_sidebar()

        # right side: pages on top, activity log underneath (drag the divider to resize).
        # The page area has a hard minimum so the log can never cover page content.
        body = tk.PanedWindow(self, orient="vertical", bg=p["line"], sashwidth=dp(5), sashrelief="flat",
                              bd=0, opaqueresize=True)
        body.grid(row=0, column=1, sticky="nsew")
        stack = ttk.Frame(body, style="App.TFrame")
        stack.columnconfigure(0, weight=1)
        stack.rowconfigure(0, weight=1)
        self.pages = {}
        for name, builder in (("rotate", self.page_rotate), ("manual", self.page_manual),
                              ("conn", self.page_conn), ("about", self.page_about)):
            f = ttk.Frame(stack, style="App.TFrame", padding=(dp(48), dp(28)))
            f.grid(row=0, column=0, sticky="nsew")
            builder(f)
            self.pages[name] = f
        body.add(stack, minsize=dp(440), stretch="always")
        body.add(self.build_log(body), minsize=dp(120), height=dp(170), stretch="never")
        self.go("rotate")
        self.log("ready - open Connection, press Pair with phone, then tap Pair a computer in the phone app")

    def build_sidebar(self):
        p, dp = self.pal, self.dp
        side = ttk.Frame(self, style="Side.TFrame", width=dp(232), padding=(dp(12), dp(20)))
        side.grid(row=0, column=0, sticky="ns")
        side.grid_propagate(False)
        side.columnconfigure(0, weight=1)
        side.rowconfigure(6, weight=1)
        ttk.Label(side, text="Airplane Remote", style="Brand.Side.TLabel").grid(
            row=0, column=0, sticky="w", padx=dp(8))
        ttk.Label(side, text="Mobile IP rotator", style="Muted.Side.TLabel").grid(
            row=1, column=0, sticky="w", padx=dp(8), pady=(0, dp(20)))
        self.nav = {}
        for i, (name, text) in enumerate(PAGES):
            b = ttk.Button(side, text=text, style="Nav.TButton", cursor="hand2",
                           command=lambda n=name: self.go(n))
            b.grid(row=2 + i, column=0, sticky="we", pady=dp(1))
            self.nav[name] = b
        st = ttk.Frame(side, style="Side.TFrame")
        st.grid(row=7, column=0, sticky="we", padx=dp(8))
        self.status_dot = Dot(st, p["side"], dp(10))
        self.status_dot.grid(row=0, column=0, padx=(0, dp(8)))
        self.status_dot.set(self.color(MUTED))
        self.status = ttk.Label(st, text="Checking…", style="Bold.Side.TLabel")
        self.status.grid(row=0, column=1, sticky="w")
        self.link_lbl = ttk.Label(st, text="Searching for phone…", style="Muted.Side.TLabel")
        self.link_lbl.grid(row=1, column=0, columnspan=2, sticky="w", pady=(dp(4), 0))
        ttk.Button(side, text=f"Theme: {self.theme_pref.title()}", style="Nav.TButton", cursor="hand2",
                   command=self.cycle_theme).grid(row=8, column=0, sticky="we", pady=(dp(10), 0))

    def cycle_theme(self):
        order = ["auto", "light", "dark"]
        self.theme_pref = order[(order.index(self.theme_pref) + 1) % 3]
        self.save()
        subprocess.Popen([sys.executable] + sys.argv)   # relaunch with the new palette
        self.destroy()

    def go(self, name):
        self.pages[name].tkraise()
        for n, b in self.nav.items():
            b.configure(style="NavSel.TButton" if n == name else "Nav.TButton")

    # ----- page 1: rotate -----
    def page_rotate(self, f):
        p, dp = self.pal, self.dp
        f.columnconfigure((0, 1), weight=1, uniform="act")
        self.header(f, "Rotate mobile IP", "Cycle the phone's radios so the carrier assigns it a new address.")

        outer, c = self.card(f, accent=False, pad=20)
        outer.grid(row=1, column=0, columnspan=2, sticky="we", pady=(0, dp(20)))
        c.columnconfigure(0, weight=1)
        ttk.Label(c, text="PHONE MOBILE IP", style="Overline.Surface.TLabel").grid(row=0, column=0, sticky="w")
        self.ip_lbl = ttk.Label(c, text="—", style="IP.Surface.TLabel")
        self.ip_lbl.grid(row=1, column=0, sticky="w")
        ttk.Label(c, text="PREVIOUS", style="Overline.Surface.TLabel").grid(
            row=0, column=1, sticky="e", padx=(dp(24), 0))
        self.before_lbl = ttk.Label(c, text="—", style="Mono.Surface.TLabel")
        self.before_lbl.grid(row=1, column=1, sticky="e")
        self.progress = ttk.Progressbar(c, style="Accent.Horizontal.TProgressbar", mode="indeterminate")
        self.progress.grid(row=2, column=0, sticky="we", pady=(dp(10), 0), padx=(0, dp(24)))
        self.result_lbl = ttk.Label(c, text=" ", style="Result.Surface.TLabel")
        self.result_lbl.grid(row=2, column=1, sticky="e", pady=(dp(10), 0))

        bar = ttk.Frame(f, style="App.TFrame")
        bar.grid(row=2, column=0, columnspan=2, sticky="we", pady=(0, dp(10)))
        ttk.Label(bar, text="Choose a method", style="H2.App.TLabel").pack(side="left")
        ttk.Label(bar, text="seconds", style="Muted.App.TLabel").pack(side="right")
        ttk.Spinbox(bar, from_=1, to=120, width=5, textvariable=self.delay, validate="key",
                    validatecommand=(self.register(lambda s: s.isdigit() or s == ""), "%P")).pack(
            side="right", padx=dp(6))
        ttk.Label(bar, text="Keep radios off for", style="Muted.App.TLabel").pack(side="right")

        def method(col, title, text, caption, style, mode):
            o, m = self.card(f, pad=16)
            o.grid(row=3, column=col, sticky="nsew", padx=(0, dp(8)) if col == 0 else (dp(8), 0))
            m.columnconfigure(0, weight=1)
            ttk.Label(m, text=title, style="H2.Surface.TLabel").grid(row=0, column=0, sticky="w")
            d = ttk.Label(m, text=caption, style="Muted.Surface.TLabel", justify="left")
            d.grid(row=1, column=0, sticky="we", pady=(dp(6), dp(14)))
            self.autowrap(d)
            b = ttk.Button(m, text=text, style=style, cursor="hand2",
                           command=lambda: self.spawn(self.rotate, mode))
            b.grid(row=2, column=0, sticky="we")
            return b

        self.rot = method(0, "Airplane cycle", ROT_AIR,
                          "Airplane mode on, hold, airplane mode off, wait for mobile data, then hotspot on.",
                          "Primary.TButton", "airplane")
        self.rot2 = method(1, "Mobile data cycle", ROT_DATA,
                           "Mobile data off, hold, mobile data on. Airplane mode is not touched.",
                           "Outlined.TButton", "data")

    # ----- page 2: manual control (live phone state lives here) -----
    def page_manual(self, f):
        p, dp = self.pal, self.dp
        f.columnconfigure(0, weight=1)
        self.header(f, "Manual control",
                    "One-off commands. Rotate already handles airplane mode and the hotspot for you.")
        outer, c = self.card(f, pad=8)
        outer.grid(row=1, column=0, sticky="we")
        c.columnconfigure(0, weight=1)
        self.mrow = {}
        for i, (key, name) in enumerate(RADIOS):
            r = 2 * i
            if i:
                tk.Frame(c, height=1, bg=p["line"]).grid(row=r - 1, column=0, columnspan=5, sticky="we")
            ttk.Label(c, text=name, style="Surface.TLabel").grid(row=r, column=0, sticky="w",
                                                                 padx=dp(8), pady=dp(10))
            dot = Dot(c, p["surface"], dp(10))
            dot.grid(row=r, column=1, padx=(dp(12), dp(6)))
            dot.set(self.color(MUTED))
            st = ttk.Label(c, text="…", style="Muted.Surface.TLabel", width=9)
            st.grid(row=r, column=2)
            ttk.Button(c, text="Turn on", style="Outlined.TButton", cursor="hand2",
                       command=lambda k=key: self.on_cmd(k, True)).grid(row=r, column=3, padx=(dp(12), dp(6)))
            ttk.Button(c, text="Turn off", style="Outlined.TButton", cursor="hand2",
                       command=lambda k=key: self.on_cmd(k, False)).grid(row=r, column=4, padx=(0, dp(8)))
            self.mrow[key] = (dot, st)

    # ----- page 3: connection -----
    def page_conn(self, f):
        dp = self.dp
        f.columnconfigure(0, weight=1)
        self.header(f, "Connection", "Press Pair, then tap \u201cPair a computer\u201d in the phone app. No key to copy.")
        outer, c = self.card(f, pad=20)
        outer.grid(row=1, column=0, sticky="we")
        c.columnconfigure(1, weight=1)

        def field(row, text):
            ttk.Label(c, text=text, style="Muted.Surface.TLabel").grid(
                row=row, column=0, sticky="w", padx=(0, dp(20)), pady=dp(8))

        field(0, "Pairing key")
        self.key_entry = ttk.Entry(c, textvariable=self.token, show="•")
        self.key_entry.grid(row=0, column=1, sticky="we")
        kb = ttk.Frame(c, style="Surface.TFrame")
        kb.grid(row=0, column=2, padx=(dp(8), 0))
        self.key_btn = ttk.Button(kb, text="Show", style="Text.TButton", width=6, command=self.toggle_key)
        self.key_btn.pack(side="left")
        ttk.Button(kb, text="Copy", style="Text.TButton", width=6, command=self.copy_key).pack(side="left")
        field(1, "Phone address")
        ttk.Entry(c, textvariable=self.host).grid(row=1, column=1, columnspan=2, sticky="we")
        field(2, "Phone port")
        ttk.Entry(c, textvariable=self.port, width=8).grid(row=2, column=1, sticky="w")

        bar = ttk.Frame(c, style="Surface.TFrame")
        bar.grid(row=3, column=0, columnspan=3, sticky="w", pady=(dp(16), 0))
        for i, (t, fn, style) in enumerate([("Pair with phone", self.pair, "Primary.TButton"),
                                            ("Check phone", self.find_phone, "Tonal.TButton"),
                                            ("Diagnose", self.diagnose, "Outlined.TButton"),
                                            ("Refresh IP", self.refresh_ip, "Outlined.TButton")]):
            ttk.Button(bar, text=t, style=style, cursor="hand2",
                       command=lambda fn=fn: self.spawn(fn)).pack(side="left", padx=(0 if i == 0 else dp(8), 0))
        note = ttk.Label(f, justify="left", style="Muted.App.TLabel",
                         text="The address is filled in automatically when the phone is found on your hotspot. "
                              "Diagnose lists the Quick Settings tiles the phone can see.")
        note.grid(row=2, column=0, sticky="we", pady=(dp(14), 0))
        self.autowrap(note)

    # ----- page 4: about -----
    def page_about(self, f):
        dp = self.dp
        f.columnconfigure(0, weight=1)
        self.header(f, "About", "Airplane Remote desktop client")
        outer, c = self.card(f, accent=False, pad=20)
        outer.grid(row=1, column=0, sticky="we")
        for i, (k, v) in enumerate((("App", "Airplane Remote"),
                                    ("Built with", "Python \u00b7 tkinter"),
                                    ("Developed by", "Sandaru Lashan"),
                                    ("Year", "2026"))):
            ttk.Label(c, text=k, style="Muted.Surface.TLabel").grid(
                row=i, column=0, sticky="w", padx=(0, dp(28)), pady=dp(6))
            ttk.Label(c, text=v, style="Bold.Surface.TLabel").grid(row=i, column=1, sticky="w")

    # ----- activity log (always visible) -----
    def build_log(self, parent):
        p, dp = self.pal, self.dp
        f = ttk.Frame(parent, style="App.TFrame", padding=(dp(48), dp(12), dp(48), dp(16)))
        f.columnconfigure(0, weight=1)
        f.rowconfigure(1, weight=1)
        head = ttk.Frame(f, style="App.TFrame")
        head.grid(row=0, column=0, sticky="we", pady=(0, dp(6)))
        ttk.Label(head, text="ACTIVITY", style="Overline.App.TLabel").pack(side="left")
        ttk.Button(head, text="Clear", style="TextApp.TButton", cursor="hand2", command=self.clear_log).pack(
            side="right")
        wrap = ttk.Frame(f, style="App.TFrame")
        wrap.grid(row=1, column=0, sticky="nsew")
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(0, weight=1)
        sb = ttk.Scrollbar(wrap, orient="vertical")
        sb.grid(row=0, column=1, sticky="ns")
        self.out = tk.Text(wrap, bg=p["log_bg"], fg=p["text"], relief="flat", bd=0, highlightthickness=1,
                           highlightbackground=p["line"], highlightcolor=p["line"], yscrollcommand=sb.set,
                           font=(self.mono, 10), padx=dp(10), pady=dp(8), wrap="word", state="disabled",
                           insertbackground=p["text"], selectbackground=p["tonal"],
                           selectforeground=p["on_tonal"])
        self.out.grid(row=0, column=0, sticky="nsew")
        sb.config(command=self.out.yview)
        for tag, level in (("err", BAD), ("ok", OK), ("warn", WARN), ("dim", MUTED)):
            self.out.tag_config(tag, foreground=self.color(level))
        return f

    def toggle_key(self):
        hidden = self.key_entry.cget("show") != ""
        self.key_entry.configure(show="" if hidden else "•")
        self.key_btn.configure(text="Hide" if hidden else "Show")

    def copy_key(self):
        self.clipboard_clear()
        self.clipboard_append(self.token.get().strip())
        self.log("pairing key copied to clipboard")

    def clear_log(self):
        self.out.configure(state="normal")
        self.out.delete("1.0", "end")
        self.out.configure(state="disabled")

    # ---------- state shown in the UI ----------
    def set_status(self, text, level):
        def upd():
            self.status.configure(text=text)
            self.status_dot.set(self.color(level))
            self.link_lbl.configure(text=f"Direct link · {self.route}" if self.route else "No direct link")
        self.after(0, upd)

    def set_before(self, old):
        self.after(0, lambda: (self.before_lbl.configure(text=old or "—"),
                               self.result_lbl.configure(text="ROTATING…", foreground=self.color(MUTED))))

    def set_result(self, changed):
        self.result_lbl.configure(text="IP CHANGED" if changed else "SAME IP",
                                  foreground=self.color(OK if changed else WARN))

    def set_busy(self, b):
        self.busy = b

        def upd():
            for btn, text in ((self.rot, ROT_AIR), (self.rot2, ROT_DATA)):
                btn.configure(text="Working…" if b else text, state="disabled" if b else "normal")
            if b:
                self.progress.start(12)
            else:
                self.progress.stop()
                self.progress.configure(value=0)
        self.after(0, upd)

    def apply_state(self, s):
        self.phone_state = s

        def upd():
            for k, _ in RADIOS:
                if k in self.pending:      # a manual command is in flight; its reply will settle the row
                    continue
                on = bool(s.get(k))
                col = self.color(OK if on else MUTED)
                txt = "—" if not s else ("On" if on else "Off")
                mdot, mlbl = self.mrow[k]
                mdot.set(col)
                mlbl.configure(text=txt, foreground=col)
        self.after(0, upd)

    def on_cmd(self, key, on):
        self.pending.add(key)
        self.mrow[key][1].configure(text="Sending…", foreground=self.color(WARN))
        self.spawn(self.set_state, key, on)

    # ---------- plumbing ----------
    def log(self, s):
        self.logq.put(f"{time.strftime('%H:%M:%S')}  {s}")

    def drain(self):
        if not self.logq.empty():
            self.out.configure(state="normal")
            while not self.logq.empty():
                line = self.logq.get()
                low = line.lower()
                tag = ("err" if any(w in low for w in ("fail", "error", "offline", "unreach", "timed out"))
                       else "ok" if any(w in low for w in (" ok", "online", "changed", "back", "done", "paired"))
                       else "warn" if "same" in low or "no root" in low else "")
                self.out.insert("end", line + "\n", tag)
            if int(self.out.index("end-1c").split(".")[0]) > 1000:    # keep the log bounded
                self.out.delete("1.0", "200.0")
            self.out.configure(state="disabled")
            self.out.see("end")
        self.after(150, self.drain)

    def save(self):
        try:
            with open(CFG, "w") as f:
                json.dump({"host": self.host.get(), "port": self.port.get(),
                           "token": self.token.get(), "delay": self.delay.get(),
                           "theme": self.theme_pref}, f)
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
        if not self.token.get().strip():
            self.set_status("Not paired", WARN)
            self.log("not paired: press 'Pair with phone', then tap 'Pair a computer' in the phone app")
            self.after(0, lambda: self.go("conn"))
            return
        self.test()
        self.refresh_ip()

    def poll(self):
        while True:
            if not self.busy and self.token.get().strip():
                r = self.call("/state", timeout=10, relay=False)
                if "error" not in r:
                    self.apply_state(r)
                    self.set_status("Connected", OK)
                else:
                    self.set_status("No direct link", WARN)
            time.sleep(10)

    def test(self):
        r = self.call("/state")
        if "error" in r:
            self.set_status("Phone unreachable", BAD)
            self.log(f"test failed: {r['error']}")
            return
        self.apply_state(r)
        if r.get("root"):
            self.set_status("Connected · root", OK)
        elif r.get("accessibility"):
            self.set_status("Connected · a11y", WARN)
            self.log("no root on phone: toggles use Quick Settings and need the screen unlocked")
        else:
            self.set_status("Enable accessibility", WARN)

    def pair(self):
        """Poll the phone's /pair until it hands over the key (it is open ~2 min after tapping
        'Pair a computer' in the app). Order does not matter: press this first or the phone first."""
        self.log("pairing: tap 'Pair a computer' in the phone app (phone must be on this network/hotspot)")
        ports = list(dict.fromkeys([self.port.get() or "8765", "8765"]))
        end, warned = time.time() + 150, False
        while time.time() < end:
            for host in dict.fromkeys([self.host.get()] + candidates()):
                for port in ports:
                    if not host:
                        continue
                    try:
                        with LAN.open(Request(f"http://{host}:{port}/pair"), timeout=2) as r:
                            j = json.loads(r.read())
                    except HTTPError as e:
                        if e.code == 401 and not warned:
                            warned = True
                            self.log(f"phone found at {host}:{port}, waiting for you to tap 'Pair a computer'")
                        continue
                    except Exception:
                        continue
                    if j.get("token"):
                        self.token.set(j["token"])
                        self.host.set(host)
                        self.port.set(str(j.get("port", port)))
                        self.route = None
                        self.save()
                        self.log(f"paired with {host}")
                        self.test()
                        self.refresh_ip()
                        return
            time.sleep(1.5)
        self.log("pairing timed out - tap 'Pair a computer' on the phone, then press Pair again")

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
        label = f"{key} -> {'ON' if on else 'OFF'}"
        self.log(f"{label}: sending…")
        self.set_status("Sending…", WARN)
        try:
            r = self.call(f"/set?what={key}&on={1 if on else 0}")
        except Exception as e:
            r = {"error": str(e)}
        finally:
            self.pending.discard(key)
        if "error" in r:
            self.log(f"{label}: error: {r['error']}")
            self.set_status("No phone", BAD)
        else:
            self.log(f"{label}: {'ok' if r.get('ok') else 'failed (phone did not reach that state)'}")
            self.set_status("Connected", OK)
        # show the phone's real state; a failed command leaves the row at what the phone reports
        self.apply_state(r["state"] if isinstance(r.get("state"), dict) else self.phone_state)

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
            self.set_before(old)
            self.log(f"rotating via {mode} (before: {old})")
            if self.find_direct():
                if self.rotate_direct(d, mode):
                    self.measure(old)
                return
            try:
                rid, q = self.send(f"/rotate?delay={d}&mode={mode}&hotspot=1")
            except Exception as e:
                self.log(f"rotate failed: {e}")
                self.set_status("Phone unreachable", BAD)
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
                        self.set_status("Phone unreachable", BAD)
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
                self.after(0, lambda: (self.ip_lbl.configure(text=new), self.set_result(changed)))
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