import os, sys
import engine
from model import AppModel


def pick_engine(model):
    s = model.settings
    forced = os.environ.get("AIRPLANE_ENGINE")
    key = forced or s.engine
    if key not in ("tk", "qt"):
        key = engine.ask_engine()
        if key is None:
            sys.exit(0)
        s.engine = key
        s.save()
    if key == "qt":
        err = engine.prepare_qt()
        if err:
            engine.notify("PySide6 unavailable", f"{err}\n\nStarting with tkinter instead.")
            key = "tk"
            if not forced:
                s.engine = key
                s.save()
    return key


def run_tk(model):
    import queue
    import tkinter as tk
    import signals
    from controller import Controller
    from views_tk.main_window import MainWindow
    root = tk.Tk()
    jobs = queue.Queue()
    signals.install(jobs.put)

    def pump():
        try:
            while True:
                jobs.get_nowait()()
        except queue.Empty:
            pass
        root.after(30, pump)

    view = MainWindow(root, model)
    controller = Controller(model, view)
    pump()
    controller.start()
    root.mainloop()


def run_qt(model):
    import signals
    from PySide6.QtCore import QObject, Signal, Slot
    from PySide6.QtWidgets import QApplication
    from controller import Controller
    from views.main_window import MainWindow

    class Bridge(QObject):
        call = Signal(object)

        def __init__(self):
            super().__init__()
            self.call.connect(self.run)

        @Slot(object)
        def run(self, fn):
            fn()

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    bridge = Bridge()
    signals.install(bridge.call.emit)
    view = MainWindow(model)
    controller = Controller(model, view)
    view.show()
    controller.start()
    sys.exit(app.exec())


if __name__ == "__main__":
    model = AppModel()
    (run_qt if pick_engine(model) == "qt" else run_tk)(model)
