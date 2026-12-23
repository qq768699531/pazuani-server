"""Disposable, offline index of character evidence and reviewed portrait pairings."""
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile

from game import character_reference
from game.character_sources import SOURCE_PATH

ROOT = Path(__file__).resolve().parents[1]


def fingerprint(value):
    return sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def portrait_stamps(folder):
    """Inspect directory metadata only. A filename never establishes a character identity."""
    if not folder.is_dir():
        return {}
    result = {}
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith("No_") and entry.name.endswith(".assetbundle") and entry.is_file():
                stat = entry.stat()
                result[entry.name] = (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    return result


class AuditCache:
    def __init__(self, path, folder):
        self.path = path
        self.configured = folder.is_dir()
        self.stamps = portrait_stamps(folder)
        logic = (Path(__file__), Path(__file__).with_name("audit_characters.py"),
                 SOURCE_PATH.with_suffix(".py"), SOURCE_PATH.parent / "domain/character_sources.py")
        self.version = fingerprint([sha256(path.read_bytes()).hexdigest() for path in logic])
        self.previous = {}
        self.snapshot = self.last = None
        self.index = {key: defaultdict(list) for key in ("number", "model", "name")}
        try:
            data = json.loads(path.read_bytes())
            if (data["version"] == self.version
                    and fingerprint([data["rows"], data["index"], data["snapshot"]]) == data["digest"]):
                self.previous = data["rows"]
                self.last = data["snapshot"]
                self.previous_index = data["index"]
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            pass
        self.rows = {}

    def unchanged(self, database, *, reuse=True):
        # A WAL can change the logical contents without touching the main file.
        # In that case read the live SQLite snapshot and reuse individual rows.
        if any(Path(str(database) + suffix).exists() for suffix in ("-wal", "-journal")):
            return False
        inputs = [database, ROOT / "backend/game/character_collection.py", SOURCE_PATH,
                  character_reference.PORTRAIT_SOURCE, character_reference.SOURCE, character_reference.SHINY_SOURCE, character_reference.SOURCE.with_suffix(".py")]
        self.snapshot = fingerprint([[(p.name, sha256(p.read_bytes()).hexdigest()) for p in inputs],
                                     sorted(self.stamps.items()), self.configured])
        if not reuse or self.snapshot != self.last:
            return False
        self.rows, self.index = self.previous, self.previous_index
        return True

    def stamp(self, model):
        return self.stamps.get(f"No_{model}.assetbundle")

    def lookup(self, *inputs):
        key = fingerprint(inputs)
        return key, self.previous.get(key)

    def add(self, key, row, normalize):
        if key in self.rows:
            return
        self.rows[key] = row
        result = row["result"]
        for field, values in (
            ("number", (result["no"], result.get("current"))),
            ("model", (result.get("model"), result.get("candidate"), result.get("currentModel"),
                       row.get("reference"))),
            ("name", (result["name"], result.get("currentName"), *row.get("options", []))),
        ):
            for value in dict.fromkeys(normalize(str(v)) for v in values if v is not None and v != ""):
                self.index[field][value].append(key)

    def save(self):
        changed = self.rows.keys() - self.previous.keys()
        removed = self.previous.keys() - self.rows.keys()
        summary = {"复用": len(self.rows) - len(changed), "核对": len(changed), "失效": len(removed)}
        if not changed and not removed and self.previous and self.snapshot == self.last:
            return summary
        if self.previous:
            affected, models = set(), set()
            for rows, keys in ((self.rows, changed), (self.previous, removed)):
                for key in keys:
                    row = rows[key]["result"]
                    affected.update(v for v in (row["no"], row.get("current")) if v is not None)
                    models.update(v for v in (row.get("model"), row.get("candidate"), row.get("currentModel"))
                                  if v is not None)
            summary["涉及图鉴号"] = sorted(affected)
            summary["涉及模型"] = sorted(models)
        data = dict(version=self.version, snapshot=self.snapshot, rows=self.rows, index=self.index,
                    digest=fingerprint([self.rows, self.index, self.snapshot]))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            temp.replace(self.path)
        finally:
            temp.unlink(missing_ok=True)
        return summary

    def find(self, field, value):
        return [self.rows[k]["result"] for k in self.index[field].get(value, ())]

    def report(self, query):
        summary = self.save()
        if query:
            summary["结果"] = self.find(*query)
        return summary
