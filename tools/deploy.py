"""Deploy the current release to Ubuntu over OpenSSH."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys

if __package__:
    from . import package_server
else:
    import package_server


def ssh_args(target):
    match = re.fullmatch(r"(?:ssh://)?((?:[\w.][\w.-]*@)?[\w][\w.-]*)(?::([0-9]+))?", target, re.ASCII)
    if not match or not 1 <= int(match[2] or 22) <= 65535:
        raise ValueError("Expected [user@]host[:port] or SSH alias")
    return ["ssh", "-T", "-o", "ClearAllForwardings=yes", "-o", "ServerAliveInterval=30",
            *(["-p", match[2]] if match[2] else []), match[1]]


def frontend_files():
    source = package_server.ROOT / "src/game/admin/frontend"
    stamp = source.parent / "dist/checksums.json"
    if not stamp.exists() or any(
        path.stat().st_mtime_ns > stamp.stat().st_mtime_ns
        for folder in (source.glob("*"), (source / "src").rglob("*"), (source / "public").rglob("*"))
        for path in folder if path.is_file()
    ):
        npm = shutil.which("npm")
        if not npm:
            raise RuntimeError("Install Node.js and npm to build the admin frontend")
        subprocess.run([npm, "ci", "--prefer-offline"], cwd=source, check=True)
        subprocess.run([npm, "run", "build"], cwd=source, check=True)
    return package_server.ensure_frontend()


def files():
    root = package_server.ROOT
    result = {}
    parents = set()
    for source, name in package_server.paths(root, frontend_files()):
        path = root / source
        if path.parent not in parents:
            if path.parent.resolve(strict=True) != path.parent:
                raise ValueError(f"Unexpected deployment directory: {source}")
            parents.add(path.parent)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or name in result:
            raise ValueError(f"Unexpected deployment file: {source}")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        result[name] = (path, info.st_size, digest)
    return result


def upload(proc, host, entries):
    script = Path(__file__).with_name("ubuntu_install.py").read_bytes()
    # Use the same buffered stream for the installer, manifest and file bodies.
    proc.stdin.write(str(len(script)).encode() + b"\n" + script)
    manifest = {name: [size, digest] for name, (_, size, digest) in entries.items()}
    proc.stdin.write(json.dumps([host, manifest]).encode() + b"\n")
    proc.stdin.flush()
    reply = proc.stdout.readline()
    if not reply:
        raise RuntimeError("Ubuntu preflight failed. Check SSH, sudo and the remote diagnostics above.")
    names = json.loads(reply)
    if not isinstance(names, list) or len(set(names)) != len(names) or not set(names) <= entries.keys():
        raise ValueError("Invalid upload request")
    total = sum(entries[name][1] for name in names)
    print(f"Uploading {len(names)}/{len(entries)} files ({total / 1048576:.2f} MiB)", flush=True)
    for name in names:
        with entries[name][0].open("rb") as stream:
            shutil.copyfileobj(stream, proc.stdin)
    proc.stdin.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="[user@]host[:port] or OpenSSH alias")
    parser.add_argument("--host", help="Public HTTP hostname or IPv4, default SSH HostName")
    args = parser.parse_args()
    ssh = ssh_args(args.target)
    host = args.host
    if not host:
        config = subprocess.check_output([*ssh[:1], "-G", *ssh[1:]], text=True)
        host = next(line.split()[1] for line in config.splitlines() if line.startswith("hostname "))
    print(f"http://{host}/admin/ will share game access WITHOUT authentication.", flush=True)
    print("Checking frontend and hashing release files...", flush=True)
    entries = files()
    command = ("if [ \"$(id -u)\" = 0 ]; then set --; else set -- sudo -n; fi; "
               "exec \"$@\" /usr/bin/python3 -I -c 'import sys; s=sys.stdin.buffer; exec(s.read(int(s.readline())))'")
    with subprocess.Popen([*ssh, command], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        upload(proc, host.lower(), entries)
        if proc.wait():
            raise RuntimeError("Deployment failed. Check remote diagnostics.")
    print(f"Deployed http://{host}/")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
