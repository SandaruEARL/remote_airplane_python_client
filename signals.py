"""Toolkit-neutral signals. emit() is safe from any thread; slots always run on the UI thread."""
import threading

_dispatch, _ui_thread = None, None


def install(dispatch):
    """Call once from the UI thread. `dispatch(fn)` must schedule fn on that thread."""
    global _dispatch, _ui_thread
    _dispatch, _ui_thread = dispatch, threading.get_ident()


class Signal:
    def __init__(self):
        self._slots = []

    def connect(self, slot):
        self._slots.append(slot)

    def emit(self, *args):
        for slot in list(self._slots):
            if _dispatch is None or threading.get_ident() == _ui_thread:
                slot(*args)
            else:
                _dispatch(lambda s=slot: s(*args))
