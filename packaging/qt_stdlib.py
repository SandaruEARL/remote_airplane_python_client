"""Print PyInstaller --hidden-import flags for the standard-library modules PySide6 loads.

The frozen app excludes PySide6 and downloads it later, so PyInstaller never sees what PySide6
needs from the standard library. Run this with PySide6 importable (PYTHONPATH)."""
import importlib.util, os, sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QWidget

app = QApplication([])
w = QWidget()
w.show()
std = sys.stdlib_module_names


def real(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ValueError, ImportError):     # pseudo-modules such as typing.io
        return False


mods = sorted(m for m in sys.modules
              if m.split(".")[0] in std and not m.startswith("_") and m not in ("sys", "builtins") and real(m))
print(" ".join(f"--hidden-import={m}" for m in mods))
