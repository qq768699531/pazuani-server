"""Linux release worker, streamed over SSH. No persistent agent required."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from zipfile import ZipFile

EXT = "game/admin/directus/"
SERVICES = ("pazuani", "pazuani-directus", "pazuani-mirror")


def digest(data):
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def inventory(root, program=False):
    result = {}
    for folder, dirs, files in os.walk(root, onerror=raise_error):
        for name in dirs + files:
            path = Path(folder) / name
            if path.is_symlink():
                raise RuntimeError(f"unexpected link: {path}")
        if "__pycache__" in dirs:
            dirs.remove("__pycache__")
        if program and Path(folder) == root / "game" and "assets" in dirs:
            dirs.remove("assets")
        for name in files:
            path = Path(folder) / name
            result[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    return result


def raise_error(error):
    raise error


def differences(old, new):
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


def verify(base, expected):
    current = base / "current"
    extensions = base / "directus/extensions"
    for path in (current, current / "game/assets", extensions):
        if not path.is_dir() or path.resolve() != path:
            raise RuntimeError(f"unexpected directory: {path}")
    drift = differences(expected, inventory(current, True))
    ext = {k[len(EXT):]: v for k, v in expected.items() if k.startswith(EXT)}
    drift += ["extensions/" + k for k in differences(ext, inventory(extensions))]
    if drift:
        raise RuntimeError("unexpected production differences: " + ", ".join(drift))


def system(action, *services):
    subprocess.run(["systemctl", action, *services], check=True, timeout=180)


def probes(base):
    sys.path.insert(0, str(base / "current"))
    from game import service
    runtime = base / "runtime"
    config = service.load_config(runtime / "original-cipher.key", runtime / "original-signature.key", 63000)
    return {service.VERSION_PATH: service.version_response(config),
            service.TEMPORARY_CREDENTIAL_PATH: service.response(
                config, {"session_id": service.TEST_SESSION_ID, "oauth_token": ""})}


def healthy(expected):
    for attempt in range(12):
        try:
            for host in ("223.254.150.120", "223-254-150-120.sslip.io"):
                for path, body in expected.items():
                    url = "https://" + host + path
                    with urllib.request.urlopen(url, timeout=5) as response:
                        if response.url != url or response.status != 200 or response.read() != body:
                            raise RuntimeError("invalid response: " + url)
            system("is-active", *SERVICES)
            print("Public version and temporary credential checks passed")
            return
        except (OSError, RuntimeError, subprocess.CalledProcessError):
            if attempt == 11:
                raise
            time.sleep(2)


def check_sessions(changes):
    if not any(any(word in name for word in ("battle", "raid", "campaign", "puzzle", "quest"))
               for name in changes):
        return
    sql = """SELECT slot, COUNT(*) FROM battle_nodes
             WHERE (slot='raid_run' AND parent IS NULL)
                OR (slot LIKE '%.battle' AND parent=0 AND field='settled' AND value='0')
             GROUP BY slot"""
    pending = subprocess.check_output(["mysql", "-N", "-B", "pazuani", "-e", sql], timeout=15)
    if pending.strip():
        raise RuntimeError("Review pending sessions before publishing: " + pending.decode())


def switch(base, stage, services, validate):
    pairs = [(base / "current", stage / "program", stage / "previous")]
    if "pazuani-directus" in services:
        pairs.append((base / "directus/extensions", stage / "extensions", stage / "previous-extensions"))
    moved = []
    try:
        system("stop", *services)
        validate("before")
        for live, new, old in pairs:
            live.rename(old)
            moved.append((live, new, old))
            new.rename(live)
        system("start", *services)
        validate("after")
        (stage / "manifest.json").replace(base / "published.json")
    except BaseException:
        if moved:
            system("stop", *services)
        for live, new, old in reversed(moved):
            if live.exists():
                live.rename(new)
            old.rename(live)
        system("start", *services)
        validate("restored")
        print("Previous program restored")
        raise


def publish(base, archive):
    info = json.loads(archive.comment)
    marker = base / "published.json"
    old = json.loads(marker.read_bytes())["files"] if marker.exists() else info["baseline"]
    new = {}
    for name in archive.namelist():
        if (name in new or ".." in Path(name).parts or name.startswith("game/assets/")
                or not (name == "server.py" or name.startswith(("game/", "database/", "tools/")))):
            raise ValueError(name)
        data = archive.read(name)
        if name.endswith(".py"):
            compile(data, name, "exec")
        new[name] = digest(data)
    verify(base, old)
    changes = differences(old, new)
    print(f"{len(changes)} changed files", *changes, sep="\n")
    expected = probes(base)
    healthy(expected)
    if not changes:
        print("Already current")
        return
    if "game/requirements.txt" in changes:
        raise RuntimeError("Review and install dependency changes separately")
    check_sessions(changes)
    services = ["pazuani"]
    if any(k.startswith(EXT) for k in changes):
        services.append("pazuani-directus")
    if info["check"]:
        return
    stage = Path(tempfile.mkdtemp(prefix="release-" + info["revision"][:12] + "-", dir=base))
    print("Release and recovery directory:", stage)
    program = stage / "program"
    archive.extractall(program)
    if differences(new, inventory(program)):
        raise RuntimeError("staging mismatch")
    if "pazuani-directus" in services:
        shutil.copytree(program / EXT, stage / "extensions")
        if differences(inventory(program / EXT), inventory(stage / "extensions")):
            raise RuntimeError("extension staging mismatch")
    shutil.copytree(base / "current/game/assets", program / "game/assets", copy_function=os.link)
    manifest = dict(revision=info["revision"], files=new)
    (stage / "manifest.json").write_text(json.dumps(manifest))
    if marker.exists():
        shutil.copy2(marker, stage / "previous.json")

    def validate(phase):
        verify(base, new if phase == "after" else old)
        if phase == "before":
            check_sessions(changes)
        else:
            healthy(expected)

    switch(base, stage, services, validate)
    print("Published", info["revision"])


if __name__ == "__main__":
    import fcntl
    os.umask(0o022)
    base = Path.cwd()
    lock = os.open(base, os.O_RDONLY)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with ZipFile(io.BytesIO(sys.stdin.buffer.read())) as archive:
        publish(base, archive)
