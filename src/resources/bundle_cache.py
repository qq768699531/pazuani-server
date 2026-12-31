"""Per-device hints for the original SystemIO.RequestDownLoad path."""

from collections import OrderedDict
from http.cookies import SimpleCookie, CookieError
import secrets
import threading


class BundleCache:
    def __init__(self, rows):
        self.rows = rows
        self.devices = OrderedDict()
        self.histories = {}
        self.lock = threading.Lock()

    def issue(self, user, device):
        if not all(isinstance(v, str) and 0 < len(v) <= 256 for v in (user, device)):
            return None
        identity = user, device
        with self.lock:
            if identity not in self.devices:
                if len(self.devices) >= 1024:
                    _, old = self.devices.popitem(last=False)
                    del self.histories[old]
                token = secrets.token_hex(24)
                self.devices[identity] = token
                self.histories[token] = OrderedDict()
            self.devices.move_to_end(identity)
            return self.devices[identity]

    def _history(self, header):
        try:
            cookie = SimpleCookie(header)
        except CookieError:
            return None
        if "bundle" in cookie:
            return self.histories.get(cookie["bundle"].value)

    def record(self, header, path):
        if path not in self.rows:
            return
        with self.lock:
            history = self._history(header)
            if history is not None:
                history[path] = self.rows[path]
                history.move_to_end(path)
                if len(history) > 256:
                    history.popitem(last=False)

    def extend(self, header, body):
        with self.lock:
            history = self._history(header)
            return body + b"".join(history.values()) if history else body
