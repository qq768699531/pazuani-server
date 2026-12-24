"""Remote half of deploy.py. Executed over SSH on Ubuntu under systemd."""

import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import subprocess
import sys
import time
import uuid


ROOT = Path("/srv/pazuani")
RUNTIME = ROOT / "runtime"
CURRENT = ROOT / "current"
UNIT = Path("/etc/systemd/system/pazuani.service")
MARK = "# Managed by pazuani deploy.py\n"
SERVICE = MARK + """[Unit]
Description=Pazuani game and admin
After=network-online.target mysql.service
Wants=network-online.target

[Service]
Type=simple
User=pazuani
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
WorkingDirectory=/srv/pazuani/current
ExecStart=/srv/pazuani/current/.venv/bin/python -B -u /srv/pazuani/current/server.py serve --runtime /srv/pazuani/runtime
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/srv/pazuani/runtime

[Install]
WantedBy=multi-user.target
"""


def validate_host(host):
    if len(host) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
                                  for x in host.split(".")):
        raise ValueError("Specify --host with a DNS name or IPv4 address")


def run(*args, data=None, capture=False, check=True):
    return subprocess.run(args, input=data, stdin=subprocess.DEVNULL if data is None else None,
                          stdout=subprocess.PIPE if capture else sys.stderr, text=True, check=check).stdout


def stage(previous, release, manifest, source, response):
    wanted = []
    for name, (size, digest) in manifest.items():
        if (name != "server.py" and not name.startswith(("game/", "database/"))
                or any(p in ("", ".", "..") for p in name.split("/")) or "\\" in name or size < 0):
            raise ValueError(f"Invalid member: {name}")
        path = release / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if previous:
            old = previous / name
            if old.is_file() and old.stat().st_size == size:
                with old.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() == digest:
                        os.link(old, path)
                        continue
        wanted.append(name)
    response.write(json.dumps(wanted).encode() + b"\n")
    response.flush()
    for name in wanted:
        left, expected = manifest[name]
        digest = hashlib.sha256()
        with (release / name).open("xb") as stream:
            while left:
                block = source.read(min(left, 1024 * 1024))
                if not block:
                    raise EOFError(f"Incomplete upload: {name}")
                digest.update(block)
                stream.write(block)
                left -= len(block)
        if digest.hexdigest() != expected:
            raise ValueError(f"Checksum mismatch: {name}")


def dependencies():
    missing = [pkg for pkg in ("python3-venv",) if run(
        "dpkg-query", "-W", "-f=${Status}", pkg, capture=True, check=False) != "install ok installed"]
    if not (RUNTIME / "private/mysql.json").exists() and not shutil.which("mysqld"):
        missing.append("mysql-server")
    if missing:
        os.environ["DEBIAN_FRONTEND"] = "noninteractive"
        run("apt-get", "update")
        run("apt-get", "install", "-y", "--no-install-recommends", *missing)
    if not run("getent", "passwd", "pazuani", capture=True, check=False):
        run("useradd", "--system", "--user-group", "--home-dir", str(ROOT),
            "--shell", "/usr/sbin/nologin", "pazuani")


def configure(host):
    private = RUNTIME / "private"
    for path in (RUNTIME, private):
        if path.is_symlink():
            raise ValueError(f"Unexpected link: {path}")
        if not path.exists():
            run("install", "-d", "-o", "pazuani", "-m", "700", path)

    def save(name, value):
        # Even if runtime was modified, never write through it as root.
        run("runuser", "-u", "pazuani", "--", "python3", "-I", "-c",
            "import os,sys; os.umask(0o077); open(sys.argv[1],'x').write(sys.stdin.read())",
            private / name, data=value)

    listener = private / "listeners.json"
    settings = dict(bind="0.0.0.0", port=80, trusted_proxies=[],
                    public_origin="http://" + host)
    if listener.exists():
        current = json.loads(listener.read_text(encoding="utf-8-sig"))
        if any(current.get(k) != v for k, v in settings.items()):
            raise ValueError("Existing listeners.json differs. Check --host and direct HTTP settings.")
    else:
        save("listeners.json", json.dumps(dict(settings, networks=["0.0.0.0/0"]), indent=2))
    if not (private / "mysql.json").exists():
        if any((private / name).exists() for name in ("mysql-password.txt", "mysql-ca.pem")):
            raise ValueError("Incomplete existing database configuration")
        run("systemctl", "enable", "--now", "mysql")
        mysql = ("mysql", "--no-defaults", "--protocol=socket", "-uroot", "-BN")
        info = run(*mysql, data="SELECT VERSION(), EXISTS(SELECT 1 FROM information_schema.schemata "
                   "WHERE schema_name='pazuani'), EXISTS(SELECT 1 FROM mysql.user WHERE User='pazuani');",
                   capture=True).strip().split("\t")
        if not info[0].startswith("8.") or info[1:] != ["0", "0"]:
            raise ValueError("Need fresh MySQL 8 or server-side mysql.json and mysql-password.txt")
        password = secrets.token_hex(24) + "Aa1!"
        run(*mysql, data=f"CREATE USER 'pazuani'@'127.0.0.1' IDENTIFIED BY '{password}';\n"
            "CREATE DATABASE pazuani CHARACTER SET utf8mb4;\n"
            "GRANT ALL ON pazuani.* TO 'pazuani'@'127.0.0.1';\n")
        save("mysql-password.txt", password)
        save("mysql.json", json.dumps(dict(host="127.0.0.1", user="pazuani")))
    if not (RUNTIME / "original-cipher.key").exists():
        print("WARNING: protocol keys missing. Signed requests unavailable.", file=sys.stderr)


def prepare(release, initialize):
    requirements = release / "game/requirements.txt"
    key = hashlib.sha256(requirements.read_bytes() + sys.implementation.cache_tag.encode()).hexdigest()
    venv = ROOT / ("venv-" + key)
    ready = venv / ".ready"
    if not ready.exists():
        run("/usr/bin/python3", "-m", "venv", venv)
        run(venv / "bin/python", "-m", "pip", "install", "-r", requirements)
        ready.touch()
    (release / ".venv").symlink_to(venv)
    for action in (("initialize", "check") if initialize else ("check",)):
        run("runuser", "-u", "pazuani", "--", venv / "bin/python", "-B",
            release / "server.py", action, "--runtime", RUNTIME)


def health(host):
    for _ in range(90):
        try:
            for path in ("/news", "/admin/", "/~app03/AssetBundles/v63000/AssetList_android.txt"):
                conn = http.client.HTTPConnection("127.0.0.1", 80, timeout=3)
                try:
                    conn.request("GET", path, headers={"Host": host})
                    response = conn.getresponse()
                    if response.status != 200:
                        break
                finally:
                    conn.close()
            else:
                run("systemctl", "is-active", "--quiet", "pazuani")
                return
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(1)
    raise RuntimeError("HTTP health check failed. See journalctl -u pazuani")


def switch(target):
    link = ROOT / (".next-" + uuid.uuid4().hex)
    link.symlink_to(target)
    link.replace(CURRENT)


def activate(previous, release, host):
    saved = UNIT.read_bytes() if UNIT.exists() else None
    changed = False
    try:
        UNIT.write_text(SERVICE)
        run("systemctl", "daemon-reload")
        switch(release)
        changed = True
        run("systemctl", "restart", "pazuani")
        health(host)
        run("systemctl", "enable", "pazuani")
    except BaseException:
        if saved is None:
            UNIT.unlink(missing_ok=True)
        else:
            UNIT.write_bytes(saved)
        run("systemctl", "daemon-reload", check=False)
        if changed:
            if previous:
                switch(previous)
                run("systemctl", "restart", "pazuani", check=False)
            else:
                run("systemctl", "stop", "pazuani", check=False)
                CURRENT.unlink()
        raise


def main():
    import fcntl

    if (platform.freedesktop_os_release()["ID"] != "ubuntu" or sys.version_info < (3, 12)
            or not Path("/run/systemd/system").exists()):
        raise RuntimeError("Requires Ubuntu with systemd and Python 3.12+")
    os.umask(0o022)
    host, manifest = json.loads(sys.stdin.buffer.readline())
    validate_host(host)
    ROOT.mkdir(exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_uid or ROOT.stat().st_mode & 0o022:
        raise ValueError("Need root-owned /srv/pazuani without group or other write access")
    with (ROOT / ".deploy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if UNIT.is_symlink() or UNIT.exists() and not UNIT.read_text().startswith(MARK):
            raise ValueError(f"Refusing to overwrite {UNIT}")
        previous = CURRENT.resolve(strict=True) if CURRENT.is_symlink() else None
        if CURRENT.exists() and (not previous or previous.parent != ROOT
                                 or not re.fullmatch("release-[0-9a-f]{32}", previous.name)):
            raise ValueError("Unmanaged current release")
        if not previous:
            import socket
            with socket.socket() as probe:
                probe.bind(("0.0.0.0", 80))
        dependencies()
        configure(host)
        release = ROOT / ("release-" + uuid.uuid4().hex)
        release.mkdir()
        try:
            stage(previous, release, manifest, sys.stdin.buffer, sys.stdout.buffer)
            prepare(release, previous is None)
            activate(previous, release, host)
        except BaseException:
            if CURRENT.resolve() != release:
                shutil.rmtree(release)
            raise
        if previous:
            shutil.rmtree(previous)


if __name__ == "__main__":
    main()
