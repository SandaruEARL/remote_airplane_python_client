"""Observable state. Widgets never talk to services; they only react to these signals."""
import json, logging, os
from dataclasses import asdict, dataclass
from signals import Signal

CFG = os.path.join(os.path.expanduser("~"), ".airplane_remote.json")
logging.basicConfig(filename=os.path.join(os.path.expanduser("~"), "airplane_remote.log"),
                    level=logging.INFO, format="%(asctime)s %(threadName)s %(message)s")


@dataclass
class Settings:
    host: str = ""
    port: str = "8765"
    token: str = ""
    delay: str = "6"
    theme: str = "auto"
    engine: str = ""        # "tk" | "qt" | "" (not chosen yet)

    @classmethod
    def load(cls):
        try:
            with open(CFG) as f:
                data = json.load(f)
            return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})
        except Exception:
            return cls()

    def save(self):
        try:
            with open(CFG, "w") as f:
                json.dump(asdict(self), f)
        except OSError:
            logging.exception("could not save settings")


class AppModel:
    def __init__(self):
        self.logged, self.status, self.ip, self.before, self.result = (Signal() for _ in range(5))
        self.radios, self.busy, self.paired = Signal(), Signal(), Signal()
        self.host_found, self.needs_pairing = Signal(), Signal()
        # logged(str)  status(text, level ok|warn|bad|muted)  ip(str)  before(str)  result(text, level)
        # radios(state dict, pending set)  busy(bool)  paired(host, port, token)  host_found(str)  needs_pairing()
        self.settings = Settings.load()
        self.state, self.pending, self.is_busy = {}, set(), False

    def log(self, text):
        logging.info(text)
        self.logged.emit(text)

    def set_state(self, state):
        self.state = state
        self.radios.emit(dict(state), set(self.pending))

    def set_busy(self, value):
        self.is_busy = value
        self.busy.emit(value)
