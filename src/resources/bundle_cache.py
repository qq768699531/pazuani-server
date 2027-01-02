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
        self.owned = {}
        self.lock = threading.Lock()

    def issue(self, user, device, avatars=()):
        if not all(isinstance(v, str) and 0 < len(v) <= 256 for v in (user, device)):
            return None
        identity = user, device
        with self.lock:
            if identity not in self.devices:
                if len(self.devices) >= 1024:
                    _, old = self.devices.popitem(last=False)
                    del self.histories[old]
                    del self.owned[old]
                token = secrets.token_hex(24)
                self.devices[identity] = token
                self.histories[token] = OrderedDict()
            self.devices.move_to_end(identity)
            token = self.devices[identity]
            self.owned[token] = {path: self.rows[path] for path in avatars if path in self.rows}
            return token

    def _token(self, header):
        try:
            cookie = SimpleCookie(header)
        except CookieError:
            return None
        if "bundle" in cookie:
            return cookie["bundle"].value

    def record(self, header, path):
        if path not in self.rows:
            return
        with self.lock:
            history = self.histories.get(self._token(header))
            if history is not None:
                history[path] = self.rows[path]
                history.move_to_end(path)
                if len(history) > 256:
                    history.popitem(last=False)

    def extend(self, header, body):
        with self.lock:
            token = self._token(header)
            if token not in self.histories:
                return body
            rows = self.owned[token] | self.histories[token]
            return body + b"".join(rows.values())
