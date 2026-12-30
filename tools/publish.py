"""Publish the committed server program through the existing OpenSSH agent."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from package_server import ROOT, program_files
from publish_remote import digest

INITIAL = "7837653614f0eae5bcf30125f14d333cf734871f"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def committed(revision):
    data = git("archive", "--format=zip", revision, "src", "tools", "LICENSE", "requirements.txt")
    with tempfile.TemporaryDirectory() as directory, ZipFile(io.BytesIO(data)) as archive:
        root = Path(directory)
        archive.extractall(root)
        return {member: (root / source).read_bytes() for source, member in program_files(root)}


def package(check):
    if git("branch", "--show-current").strip() != b"main":
        raise SystemExit("Publish from main only")
    revision = git("rev-parse", "HEAD").decode().strip()
    if git("status", "--porcelain", "--untracked-files=all", "--", "src", "tools", "LICENSE", "requirements.txt"):
        raise SystemExit("Commit program and tool changes before publishing")
    files = committed(revision)
    for name, data in files.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
        elif name.endswith(".json"):
            json.loads(data)
    baseline = {k: digest(v) for k, v in committed(INITIAL).items()}
    print(revision, len(files), "program files", flush=True)
    stream = io.BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        archive.comment = json.dumps(dict(check=check, revision=revision, baseline=baseline)).encode()
        for name, data in files.items():
            archive.writestr(name, data)
    return stream.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="read-only production comparison")
    mode.add_argument("--apply", action="store_true", help="publish to production")
    mode.add_argument("--offline", action="store_true", help="validate the package without SSH")
    args = parser.parse_args()
    data = package(not args.apply)
    if args.offline:
        return
    worker = Path(__file__).with_name("publish_remote.py").read_bytes()
    command = ("cd /srv/pazuani && venv/bin/python -IBu -c "
               f"'import sys; exec(sys.stdin.buffer.read({len(worker)}))'")
    ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ConnectTimeout=15", "-o", "IdentitiesOnly=yes", "-i",
           str(ROOT / "artifacts/pazuani-ssh-10197.pub"), "-p", "10197", "root@223.254.150.120"]
    sys.exit(subprocess.run([*ssh, command], input=worker + data).returncode)


if __name__ == "__main__":
    main()
