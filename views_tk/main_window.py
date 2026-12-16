"""tkinter view. Same contract as views/main_window.py: reacts to model signals, emits intents."""
import subprocess, sys, time
import tkinter as tk
from tkinter import ttk
from engine import restart_with
from signals import Signal
from views.theme import DARK, LIGHT

RADIOS = (("airplane", "Airplane mode"), ("wifi", "Wi-Fi"), ("bluetooth", "Bluetooth"),
          ("data", "Mobile data"), ("hotspot", "Hotspot"))

STYLES = {
    "bg":        lambda p: dict(bg=p["bg"]),
    "text":      lambda p: dict(bg=p["bg"], fg=p["text"]),
    "muted":     lambda p: dict(bg=p["bg"], fg=p["muted"]),
    "side":      lambda p: dict(bg=p["side"]),
    "sidetext":  lambda p: dict(bg=p["side"], fg=p["text"]),
    "card":      lambda p: dict(bg=p["surface"], highlightbackground=p["line"], highlightcolor=p["line"]),
    "cardtext":  lambda p: dict(bg=p["surface"], fg=p["text"]),
    "cardmuted": lambda p: dict(bg=p["surface"], fg=p["muted"]),
    "button":    lambda p: dict(bg=p["raised"], fg=p["text"], activebackground=p["line"],
                                activeforeground=p["text"], disabledforeground=p["muted"]),
    "primary":   lambda p: dict(bg=p["accent"], fg=p["on_accent"], activebackground=p["accent"],
                                activeforeground=p["on_accent"], disabledforeground=p["raised"]),
    "nav":       lambda p: dict(bg=p["side"], fg=p["muted"], activebackground=p["raised"], activeforeground=p["accent"]),
    "navon":     lambda p: dict(bg=p["raised"], fg=p["accent"], activebackground=p["raised"], activeforeground=p["accent"]),
    "entry":     lambda p: dict(bg=p["raised"], fg=p["text"], insertbackground=p["text"],
                                highlightbackground=p["line"], highlightcolor=p["accent"]),
    "log":       lambda p: dict(bg=p["surface"], fg=p["text"], highlightbackground=p["line"], highlightcolor=p["line"]),
}


def system_dark():
    try:
        if sys.platform.startswith("win"):
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
        out = subprocess.check_output(["gsettings", "get", "org.gnome.desktop.interface", "color-scheme"],
                                      text=True, timeout=2)
        return "dark" in out
    except Exception:
        return False


class MainWindow:
    def __init__(self, root, model):
        self.root, self.m = root, model
        s = model.settings
        self.rotate_requested, self.radio_requested, self.action_requested = Signal(), Signal(), Signal()
        self.pal, self.styled, self.levels = LIGHT, [], {}
        root.title("Airplane Remote")
        root.geometry("1000x720")
        root.minsize(760, 560)
        root.protocol("WM_DELETE_WINDOW", self.close)

        body = self.w(tk.Frame(root), "bg")
        body.pack(fill="both", expand=True)
        side = self.w(tk.Frame(body, width=230), "side")
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self.w(tk.Label(side, text="Airplane Remote", font=("", 14, "bold"), anchor="w"),
               "sidetext").pack(fill="x", padx=16, pady=(20, 16))

        right = self.w(tk.Frame(body), "bg")
        right.pack(side="left", fill="both", expand=True)
        log_box = self.w(tk.Frame(right), "bg")
        log_box.pack(side="bottom", fill="x", padx=16, pady=(0, 12))
        self.out = self.w(tk.Text(log_box, height=9, wrap="word", relief="flat", bd=0, padx=8, pady=6,
                                  highlightthickness=1, state="disabled"), "log")
        self.out.pack(fill="x")
        self.pages = self.w(tk.Frame(right), "bg")
        self.pages.pack(side="top", fill="both", expand=True)
        self.pages.rowconfigure(0, weight=1)
        self.pages.columnconfigure(0, weight=1)

        self.frames, self.navs = [], []
        for i, (text, build) in enumerate((("Rotate IP", self.page_rotate), ("Manual control", self.page_manual),
                                           ("Connection", self.page_conn), ("About", self.page_about))):
            b = self.btn(side, text, lambda i=i: self.go(i), "nav")
            b.config(anchor="w")
            b.pack(fill="x", padx=8, pady=2)
            self.navs.append(b)
            page = self.w(tk.Frame(self.pages), "bg")
            page.grid(row=0, column=0, sticky="nsew")
            self.w(tk.Label(page, text=text, font=("", 20, "bold"), anchor="w"), "text").pack(
                fill="x", padx=36, pady=(24, 12))
            build(page)
            self.frames.append(page)
            root.bind(f"<Control-Key-{i + 1}>", lambda e, i=i: self.go(i))
        self.theme_btn = self.btn(side, "", self.cycle_theme, "nav")
        self.theme_btn.config(anchor="w")
        self.theme_btn.pack(side="bottom", fill="x", padx=8, pady=(2, 12))
        self.status_lbl = self.w(tk.Label(side, text="● Checking…", anchor="w"), "sidetext")
        self.status_lbl.pack(side="bottom", fill="x", padx=16, pady=4)
        root.bind("<F5>", lambda e: self.action_requested.emit("refresh_ip"))
        root.bind("<Control-l>", lambda e: self.clear_log())

        for sig, slot in ((model.logged, self.on_log), (model.status, self.on_status),
                          (model.ip, lambda t: self.ip.config(text=t)), (model.before, self.on_before),
                          (model.result, self.on_result), (model.radios, self.on_radios),
                          (model.busy, self.on_busy), (model.paired, self.on_paired),
                          (model.host_found, lambda h: self.vars["host"].set(h)),
                          (model.needs_pairing, lambda: self.go(2))):
            sig.connect(slot)
        self.go(0)
        self.apply_theme()

    # ----- widget helpers -----
    def w(self, widget, role):
        self.styled.append((widget, role))
        widget.config(**STYLES[role](self.pal))
        return widget

    def btn(self, parent, text, cmd, role="button"):
        return self.w(tk.Button(parent, text=text, command=cmd, relief="flat", bd=0, padx=14, pady=7,
                                cursor="hand2"), role)

    def card(self, parent):
        f = self.w(tk.Frame(parent, highlightthickness=1), "card")
        f.pack(fill="x", padx=36, pady=(0, 12))
        return f

    def lbl(self, parent, text, role="cardtext", **kw):
        return self.w(tk.Label(parent, text=text, anchor="w", **kw), role)

    def entry(self, parent, var, **kw):
        return self.w(tk.Entry(parent, textvariable=var, relief="flat", highlightthickness=1, **kw), "entry")

    # ----- pages -----
    def page_rotate(self, page):
        c = self.card(page)
        c.columnconfigure(0, weight=1)
        self.lbl(c, "Phone mobile IP", "cardmuted").grid(row=0, column=0, sticky="w", padx=14, pady=(12, 0))
        self.ip = self.lbl(c, "—", font=("Consolas", 30, "bold"))
        self.ip.grid(row=1, column=0, sticky="w", padx=14)
        self.prev = self.lbl(c, "Previous: —", "cardmuted")
        self.prev.grid(row=0, column=1, sticky="e", padx=14, pady=(12, 0))
        self.res = self.lbl(c, "")
        self.res.grid(row=1, column=1, sticky="e", padx=14)
        self.progress = ttk.Progressbar(c, mode="indeterminate")
        self.progress.grid(row=2, column=0, columnspan=2, sticky="ew", padx=14, pady=(8, 14))

        row = self.w(tk.Frame(page), "bg")
        row.pack(fill="x", padx=36, pady=(0, 12))
        self.w(tk.Label(row, text="Keep radios off for"), "text").pack(side="left")
        self.delay = tk.StringVar(value=str(self.m.settings.delay or 6))
        self.delay.trace_add("write", self.on_delay)
        self.w(tk.Spinbox(row, from_=1, to=120, width=5, textvariable=self.delay, relief="flat",
                          highlightthickness=1), "entry").pack(side="left", padx=8)
        self.w(tk.Label(row, text="s"), "text").pack(side="left")
        self.rot = []
        for text, mode, role in (("Rotate with airplane", "airplane", "primary"),
                                 ("Rotate with mobile data", "data", "button")):
            b = self.btn(page, text, lambda mode=mode: self.rotate_requested.emit(mode), role)
            b.pack(fill="x", padx=36, pady=4)
            self.rot.append((b, text))

    def page_manual(self, page):
        c = self.card(page)
        c.columnconfigure(1, weight=1)
        self.rows = {}
        for r, (key, name) in enumerate(RADIOS):
            self.lbl(c, name).grid(row=r, column=0, sticky="w", padx=14, pady=8)
            self.rows[key] = self.lbl(c, "…")
            self.rows[key].grid(row=r, column=1, sticky="w", padx=8)
            for col, on in ((2, True), (3, False)):
                self.btn(c, "Turn on" if on else "Turn off",
                         lambda k=key, on=on: self.on_radio_click(k, on)).grid(row=r, column=col, padx=4, pady=6)

    def page_conn(self, page):
        s = self.m.settings
        c = self.card(page)
        c.columnconfigure(1, weight=1)
        self.vars = {k: tk.StringVar(value=getattr(s, k)) for k in ("token", "host", "port")}
        for k, var in self.vars.items():
            var.trace_add("write", lambda *_, k=k: setattr(s, k, self.vars[k].get()))
        self.token = self.entry(c, self.vars["token"], show="•")
        for r, (text, e) in enumerate((("Pairing key", self.token),
                                       ("Phone address", self.entry(c, self.vars["host"])),
                                       ("Phone port", self.entry(c, self.vars["port"])))):
            self.lbl(c, text, "cardmuted").grid(row=r, column=0, sticky="w", padx=14, pady=8)
            e.grid(row=r, column=1, sticky="ew", padx=8, pady=8, ipady=4)
        self.btn(c, "Show / hide", self.toggle_key).grid(row=0, column=2, padx=4)
        self.btn(c, "Copy", self.copy_key).grid(row=0, column=3, padx=(4, 14))

        row = self.w(tk.Frame(page), "bg")
        row.pack(fill="x", padx=36, pady=(0, 12))
        for text, action in (("Pair with phone", "pair"), ("Check phone", "find_phone"),
                             ("Diagnose", "diagnose"), ("Refresh IP", "refresh_ip")):
            self.btn(row, text, lambda a=action: self.action_requested.emit(a),
                     "primary" if action == "pair" else "button").pack(side="left", padx=(0, 8))

        row = self.w(tk.Frame(page), "bg")
        row.pack(fill="x", padx=36, pady=(8, 0))
        self.w(tk.Label(row, text="Interface: tkinter"), "text").pack(side="left")
        self.btn(row, "Switch to PySide6", lambda: restart_with(s, "qt")).pack(side="left", padx=12)
        self.w(tk.Label(row, text="Downloads about 85 MB the first time."), "muted").pack(side="left")

    def page_about(self, page):
        self.w(tk.Label(page, text="Airplane Remote desktop client\nBuilt with Python and tkinter\n"
                                   "Developed by Sandaru Lashan, 2026", justify="left", anchor="w"),
               "text").pack(fill="x", padx=36)

    # ----- view-only behaviour -----
    def go(self, i):
        self.frames[i].tkraise()
        self.current = i
        for n, b in enumerate(self.navs):
            self.set_role(b, "navon" if n == i else "nav")

    def set_role(self, widget, role):
        self.styled = [(w, role if w is widget else r) for w, r in self.styled]
        widget.config(**STYLES[role](self.pal))

    def toggle_key(self):
        self.token.config(show="" if self.token.cget("show") else "•")

    def copy_key(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.vars["token"].get().strip())

    def on_delay(self, *_):
        try:
            self.m.settings.delay = str(max(1, min(120, int(self.delay.get()))))
        except ValueError:
            pass

    def apply_theme(self):
        pref = self.m.settings.theme
        self.pal = DARK if pref == "dark" or (pref == "auto" and system_dark()) else LIGHT
        for widget, role in self.styled:
            widget.config(**STYLES[role](self.pal))
        for widget, level in self.levels.items():
            widget.config(fg=self.pal.get(level, self.pal["muted"]))
        for level in ("text", "ok", "bad"):
            self.out.tag_configure(level, foreground=self.pal[level])
        self.root.config(bg=self.pal["bg"])
        self.theme_btn.config(text=f"Theme: {pref.title()}")

    def cycle_theme(self):
        order = ["auto", "light", "dark"]
        s = self.m.settings
        s.theme = order[(order.index(s.theme) + 1) % 3]
        s.save()
        self.apply_theme()

    def paint(self, widget, text, level):
        widget.config(text=text, fg=self.pal.get(level, self.pal["muted"]))
        self.levels[widget] = level

    def on_radio_click(self, key, on):
        self.paint(self.rows[key], "Sending…", "warn")
        self.radio_requested.emit(key, on)

    def clear_log(self):
        self.out.config(state="normal")
        self.out.delete("1.0", "end")
        self.out.config(state="disabled")

    # ----- model slots -----
    def on_log(self, text):
        low = text.lower()
        level = ("bad" if any(w in low for w in ("fail", "error", "offline", "unreach", "timed out"))
                 else "ok" if any(w in low for w in (" ok", "online", "changed", "done", "paired"))
                 else "text")
        self.out.config(state="normal")
        self.out.insert("end", f"{time.strftime('%H:%M:%S')}  {text}\n", level)
        if int(self.out.index("end-1c").split(".")[0]) > 1000:
            self.out.delete("1.0", "2.0")
        self.out.see("end")
        self.out.config(state="disabled")

    def on_status(self, text, level):
        self.paint(self.status_lbl, "● " + text, level)

    def on_before(self, ip):
        self.prev.config(text=f"Previous: {ip}")
        self.paint(self.res, "Rotating…", "muted")

    def on_result(self, text, level):
        self.paint(self.res, text, level)

    def on_radios(self, state, pending):
        for key, widget in self.rows.items():
            if key not in pending:
                on = bool(state.get(key))
                self.paint(widget, ("On" if on else "Off") if state else "—", "ok" if on else "muted")

    def on_busy(self, busy):
        for b, text in self.rot:
            b.config(state="disabled" if busy else "normal", text="Working…" if busy else text)
        self.progress.start(12) if busy else self.progress.stop()

    def on_paired(self, host, port, token):
        for k, v in (("host", host), ("port", port), ("token", token)):
            self.vars[k].set(v)

    def close(self):
        self.m.settings.save()
        self.root.destroy()
