import html, time
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import *
from engine import restart_with
from .theme import DARK, LIGHT, QSS

RADIOS = (("airplane", "Airplane mode"), ("wifi", "Wi-Fi"), ("bluetooth", "Bluetooth"),
          ("data", "Mobile data"), ("hotspot", "Hotspot"))


def label(text, name=""):
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(name == "muted")
    return w


def button(text, slot, name=""):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(lambda _=False: slot())
    return b


def card():
    f = QFrame()
    f.setObjectName("card")
    return f, QGridLayout(f)


class MainWindow(QMainWindow):
    rotate_requested = Signal(str)
    radio_requested = Signal(str, bool)
    action_requested = Signal(str)

    def __init__(self, model):
        super().__init__()
        self.m, s = model, model.settings
        self.setWindowTitle("Airplane Remote")
        self.resize(1000, 720)
        root = QWidget()
        self.setCentralWidget(root)
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)

        side = QWidget(objectName="side")
        side.setAttribute(Qt.WA_StyledBackground)
        side.setFixedWidth(230)
        nav = QVBoxLayout(side)
        nav.addWidget(label("Airplane Remote", "brand"))
        self.pages, self.group = QStackedWidget(), QButtonGroup(self)
        for i, (text, build) in enumerate((("Rotate IP", self.page_rotate), ("Manual control", self.page_manual),
                                           ("Connection", self.page_conn), ("About", self.page_about))):
            b = button(text, lambda i=i: self.go(i), "nav")
            b.setCheckable(True)
            self.group.addButton(b, i)
            nav.addWidget(b)
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(36, 24, 36, 16)
            lay.addWidget(label(text, "title"))
            build(lay)
            lay.addStretch()
            self.pages.addWidget(page)
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self, lambda i=i: self.go(i))
        nav.addStretch()
        self.status_lbl = label("● Checking…")
        nav.addWidget(self.status_lbl)
        self.theme_btn = button("", self.cycle_theme, "nav")
        nav.addWidget(self.theme_btn)
        row.addWidget(side)

        split = QSplitter(Qt.Vertical)
        split.addWidget(self.pages)
        self.out = QPlainTextEdit(readOnly=True)
        self.out.setMaximumBlockCount(1000)
        split.addWidget(self.out)
        split.setSizes([540, 180])
        split.setChildrenCollapsible(False)
        row.addWidget(split)

        QShortcut(QKeySequence("F5"), self, lambda: self.action_requested.emit("refresh_ip"))
        QShortcut(QKeySequence("Ctrl+L"), self, self.out.clear)
        for sig, slot in ((model.logged, self.on_log), (model.status, self.on_status), (model.ip, self.ip.setText),
                          (model.before, self.on_before), (model.result, self.on_result),
                          (model.radios, self.on_radios), (model.busy, self.on_busy),
                          (model.paired, self.on_paired), (model.host_found, self.host.setText),
                          (model.needs_pairing, self.show_connection)):
            sig.connect(slot)
        self.go(0)
        self.apply_theme()

    # ----- pages -----
    def page_rotate(self, lay):
        f, g = card()
        g.addWidget(label("Phone mobile IP", "muted"), 0, 0)
        self.ip, self.prev, self.res = label("—", "ip"), label("Previous: —", "muted"), label("")
        g.addWidget(self.ip, 1, 0)
        g.addWidget(self.prev, 0, 1, Qt.AlignRight)
        g.addWidget(self.res, 1, 1, Qt.AlignRight)
        self.progress = QProgressBar(textVisible=False)
        g.addWidget(self.progress, 2, 0, 1, 2)
        lay.addWidget(f)
        delay = QSpinBox(minimum=1, maximum=120, suffix=" s")
        delay.setValue(int(self.m.settings.delay or 6))
        delay.valueChanged.connect(lambda v: setattr(self.m.settings, "delay", str(v)))
        h = QHBoxLayout()
        h.addWidget(label("Keep radios off for"))
        h.addWidget(delay)
        h.addStretch()
        lay.addLayout(h)
        self.rot = []
        for text, mode, name in (("Rotate with airplane", "airplane", "primary"),
                                 ("Rotate with mobile data", "data", "")):
            b = button(text, lambda mode=mode: self.rotate_requested.emit(mode), name)
            self.rot.append((b, text))
            lay.addWidget(b)

    def page_manual(self, lay):
        f, g = card()
        self.rows = {}
        for r, (key, name) in enumerate(RADIOS):
            g.addWidget(label(name), r, 0)
            self.rows[key] = label("…")
            g.addWidget(self.rows[key], r, 1)
            for col, on in ((2, True), (3, False)):
                g.addWidget(button("Turn on" if on else "Turn off",
                                   lambda k=key, on=on: self.on_radio_click(k, on)), r, col)
        lay.addWidget(f)

    def page_conn(self, lay):
        f, g = card()
        self.token, self.host, self.port = (QLineEdit(getattr(self.m.settings, k)) for k in ("token", "host", "port"))
        self.token.setEchoMode(QLineEdit.Password)
        for r, (text, edit, key) in enumerate((("Pairing key", self.token, "token"),
                                               ("Phone address", self.host, "host"),
                                               ("Phone port", self.port, "port"))):
            g.addWidget(label(text, "muted"), r, 0)
            g.addWidget(edit, r, 1)
            edit.textChanged.connect(lambda v, k=key: setattr(self.m.settings, k, v))
        g.addWidget(button("Show / hide", self.toggle_key), 0, 2)
        g.addWidget(button("Copy", lambda: QGuiApplication.clipboard().setText(self.token.text().strip())), 0, 3)
        lay.addWidget(f)
        h = QHBoxLayout()
        for text, action in (("Pair with phone", "pair"), ("Check phone", "find_phone"),
                             ("Diagnose", "diagnose"), ("Refresh IP", "refresh_ip")):
            h.addWidget(button(text, lambda a=action: self.action_requested.emit(a),
                               "primary" if action == "pair" else ""))
        h.addStretch()
        lay.addLayout(h)
        h = QHBoxLayout()
        h.addWidget(label("Interface: PySide6", "muted"))
        h.addWidget(button("Switch to tkinter", lambda: restart_with(self.m.settings, "tk")))
        h.addStretch()
        lay.addLayout(h)

    def page_about(self, lay):
        lay.addWidget(label("Airplane Remote desktop client\nBuilt with Python and PySide6\n"
                            "Developed by Sandaru Lashan, 2026"))

    # ----- view-only behaviour -----
    def go(self, i):
        self.pages.setCurrentIndex(i)
        self.group.button(i).setChecked(True)

    def show_connection(self):
        self.go(2)

    def toggle_key(self):
        hidden = self.token.echoMode() == QLineEdit.Password
        self.token.setEchoMode(QLineEdit.Normal if hidden else QLineEdit.Password)

    def apply_theme(self):
        pref = self.m.settings.theme
        dark = pref == "dark" or (pref == "auto" and
                                  QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark)
        self.pal = DARK if dark else LIGHT
        self.setStyleSheet(QSS.format(**self.pal))
        self.theme_btn.setText(f"Theme: {pref.title()}")

    def cycle_theme(self):
        order = ["auto", "light", "dark"]
        s = self.m.settings
        s.theme = order[(order.index(s.theme) + 1) % 3]
        s.save()
        self.apply_theme()

    def paint(self, w, text, level):
        w.setText(text)
        w.setStyleSheet(f"color:{self.pal.get(level, self.pal['muted'])}")

    def on_radio_click(self, key, on):
        self.paint(self.rows[key], "Sending…", "warn")
        self.radio_requested.emit(key, on)

    # ----- model slots -----
    def on_log(self, text):
        low = text.lower()
        level = ("bad" if any(w in low for w in ("fail", "error", "offline", "unreach", "timed out"))
                 else "ok" if any(w in low for w in (" ok", "online", "changed", "done", "paired"))
                 else "text")
        self.out.appendHtml(f'<span style="color:{self.pal[level]}">{time.strftime("%H:%M:%S")}  '
                            f'{html.escape(text)}</span>')

    def on_status(self, text, level):
        self.paint(self.status_lbl, "● " + text, level)

    def on_before(self, ip):
        self.prev.setText(f"Previous: {ip}")
        self.paint(self.res, "Rotating…", "muted")

    def on_result(self, text, level):
        self.paint(self.res, text, level)

    def on_radios(self, state, pending):
        for key, w in self.rows.items():
            if key not in pending:
                on = bool(state.get(key))
                self.paint(w, ("On" if on else "Off") if state else "—", "ok" if on else "muted")

    def on_busy(self, busy):
        for b, text in self.rot:
            b.setEnabled(not busy)
            b.setText("Working…" if busy else text)
        self.progress.setRange(0, 0 if busy else 1)

    def on_paired(self, host, port, token):
        self.host.setText(host)
        self.port.setText(port)
        self.token.setText(token)

    def closeEvent(self, e):
        self.m.settings.save()
        super().closeEvent(e)
