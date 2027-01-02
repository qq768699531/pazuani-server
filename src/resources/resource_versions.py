"""Persistent per-bundle counters for the v63000 preloading lists."""

import hashlib
import json
from pathlib import Path
import re
import tempfile


ROOT_PATH = "/~app03/AssetBundles/v63000"


class ResourceVersions:
    def __init__(self, path):
        self.path = path
        self.records = {}
        self.current = {}
        self.changed = False
        if path is None:
            return
        if path.is_symlink():
            raise ValueError("unexpected resource version link")
        if not path.exists():
            return
        records = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(records, dict) or not records:
            raise ValueError("invalid resource version index")
        for entry in records.values():
            if not (isinstance(entry, list) and len(entry) == 2
                    and isinstance(entry[0], str) and re.fullmatch("[0-9a-f]{64}", entry[0])
                    and type(entry[1]) is int and 0 <= entry[1] < 2**63):
                raise ValueError("invalid resource version entry")
        self.records = records

    def register(self, name, file):
        # The same logical bundle can appear in both lists. Absolute paths,
        # modification times and the ordering of the lists are irrelevant.
        if name not in self.current:
            body = file.read_bytes()
            digest = hashlib.sha256(body).hexdigest()
            previous = self.records.get(name)
            version = 0 if previous is None else previous[1] + (previous[0] != digest)
            if version >= 2**63:
                raise OverflowError("resource version exceeds Int64")
            if previous != [digest, version]:
                self.records[name] = [digest, version]
                self.changed = True
            self.current[name] = (version, len(body), digest)
        return self.current[name]

    def publish(self):
        # Keep absent names so removal and subsequent restoration never reset a counter.
        if self.path is None or not self.changed:
            return
        output = tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False)
        temporary = Path(output.name)
        try:
            with output:
                output.write(json.dumps(self.records, sort_keys=True).encode("utf-8"))
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)
