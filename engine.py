"""UI engine choice. tkinter ships with the app; PySide6 is fetched on demand into the user data dir."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, threading, zipfile
from urllib.request import urlopen

PYSIDE_VERSION = "6.12.1"
WHEELS = ("PySide6-Essentials", "shiboken6")


def data_dir():
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "AirplaneRemote")
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "airplane-remote")


def pack_dir():
    return os.path.join(data_dir(), f"pyside6-{PYSIDE_VERSION}")


def _wheel(name):
    with urlopen(f"https://pypi.org/pypi/{name}/{PYSIDE_VERSION}/json", timeout=30) as r:
        files = json.load(r)["urls"]
    for f in files:
        fn = f["filename"]
        if not fn.endswith(".whl"):
            continue
        if (sys.platform.startswith("win") and "win_amd64" in fn) or \
           (not sys.platform.startswith("win") and "manylinux" in fn and "x86_64" in fn):
            return f["url"], f["digests"]["sha256"], f["size"]
    raise RuntimeError(f"no {name} {PYSIDE_VERSION} wheel for this system")


def download_pyside(progress=lambda fraction, text: None):
    """Download, verify and unpack the PySide6 wheels into pack_dir(). Wheels are plain zips."""
    target = pack_dir()
    tmp = target + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    try:
        specs = [_wheel(n) for n in WHEELS]
        total, done = sum(s[2] for s in specs), 0
        for url, sha, _ in specs:
            h = hashlib.sha256()
            with tempfile.TemporaryFile() as f, urlopen(url, timeout=60) as r:
                while chunk := r.read(1 << 18):
                    f.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    progress(done / total, f"Downloading PySide6…  {done >> 20} / {total >> 20} MB")
                if h.hexdigest() != sha:
                    raise RuntimeError("download is corrupted (checksum mismatch)")
                progress(done / total, "Unpacking…")
                f.seek(0)
                with zipfile.ZipFile(f) as z:
                    z.extractall(tmp)
        shutil.rmtree(target, ignore_errors=True)
        os.rename(tmp, target)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def _try_import():
    """None when PySide6 loads, else the error text."""
    try:
        import PySide6.QtWidgets  # noqa: F401
        return None
    except Exception as e:
        for name in [m for m in sys.modules if m.split(".")[0] in ("PySide6", "shiboken6")]:
            del sys.modules[name]
        return f"{type(e).__name__}: {e}"


def prepare_qt():
    """Make PySide6 importable, downloading it first if needed. Returns None or an error text."""
    if os.path.isdir(pack_dir()):
        sys.path.insert(0, pack_dir())
    err = _try_import()
    if err is None or os.path.isdir(pack_dir()):
        return err          # already downloaded and still failing: usually missing system libraries
    e = _download_window()
    if e:
        return f"Could not download PySide6: {e}"
    sys.path.insert(0, pack_dir())
    return _try_import()


def restart_with(settings, key):
    settings.engine = key
    settings.save()
    cmd = [sys.executable] + (sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv)
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    env.pop("AIRPLANE_ENGINE", None)
    subprocess.Popen(cmd, env=env, close_fds=True)
    os._exit(0)


# ----- small tkinter dialogs (tkinter is always available, even when the app runs on Qt) -----
def ask_engine():
    """First-run chooser. Returns 'tk', 'qt', or None if the window was closed."""
    import tkinter as tk
    root = tk.Tk()
    root.title("Airplane Remote")
    root.resizable(False, False)
    var, picked = tk.StringVar(value="tk"), []
    tk.Label(root, text="Choose the interface", font=("", 13, "bold")).pack(anchor="w", padx=20, pady=(16, 8))
    for key, title, note in (("tk", "tkinter", "Starts instantly. Nothing to download."),
                             ("qt", "PySide6", "Modern look. One-time download of about 85 MB.")):
        tk.Radiobutton(root, text=title, variable=var, value=key).pack(anchor="w", padx=20)
        tk.Label(root, text=note, fg="#667085").pack(anchor="w", padx=46, pady=(0, 6))
    tk.Label(root, text="You can switch later under Connection.", fg="#667085").pack(anchor="w", padx=20, pady=(4, 8))
    tk.Button(root, text="Continue", width=12, command=lambda: (picked.append(var.get()), root.destroy())
              ).pack(anchor="e", padx=20, pady=(0, 16))
    root.mainloop()
    return picked[0] if picked else None


def _download_window():
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title("Airplane Remote")
    root.resizable(False, False)
    lbl = tk.Label(root, text="Preparing…", width=48, padx=20, pady=14)
    lbl.pack()
    bar = ttk.Progressbar(root, length=360, maximum=1.0)
    bar.pack(padx=20, pady=(0, 18))
    st = {"err": None, "pct": 0.0, "text": "Preparing…", "done": False}

    def work():
        try:
            download_pyside(lambda f, t: st.update(pct=f, text=t))
        except Exception as e:
            st["err"] = e
        st["done"] = True

    def tick():
        lbl.config(text=st["text"])
        bar["value"] = st["pct"]
        root.destroy() if st["done"] else root.after(100, tick)

    threading.Thread(target=work, daemon=True).start()
    tick()
    root.mainloop()
    return st["err"]


def notify(title, text):
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    messagebox.showwarning(title, text)
    root.destroy()
