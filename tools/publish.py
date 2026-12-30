"""本地用 start.bat 验收后，提交到 main。双击 publish.bat 直接发布，无需推送。"""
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

# 首次发布用已与正式服核对的提交。打包时需保留这段 Git 历史。
INITIAL = "7837653614f0eae5bcf30125f14d333cf734871f"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def committed(revision):
    data = git("archive", "--format=zip", revision, "src", "tools", "LICENSE", "requirements.txt")
    with tempfile.TemporaryDirectory() as directory, ZipFile(io.BytesIO(data)) as archive:
        root = Path(directory)
        if revision == INITIAL:
            # 已核对的首次部署清单固定，不能随当前打包规则改变。
            excluded = {"restore_characters.py", "skill_research.py", "skill_simulation.py", "copy_preview_assets.py"}
            files = {name[4:]: archive.read(name) for name in archive.namelist()
                     if name.startswith("src/") and not name.endswith("/") and Path(name).name not in excluded}
            for name in ("LICENSE", "requirements.txt"):
                files["game/" + name] = archive.read(name)
            for name in ("directus_avatars.py", "directus_characters.py", "render_avatars.py", "pazuani-avatar-sync.service"):
                files["tools/" + name] = archive.read("tools/" + name)
            return files
        archive.extractall(root)
        # 只取程序清单。包含资源的安装包由 package_server.build 生成。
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
    mode.add_argument("--check", action="store_true", help="只读比对正式服文件并检查服务和公网接口")
    mode.add_argument("--apply", action="store_true", help="预检后发布，有变化时短暂停服")
    mode.add_argument("--offline", action="store_true", help="仅在本机打包并检查 Python 和 JSON")
    args = parser.parse_args()
    data = package(not args.apply)
    if args.offline:
        return
    worker = Path(__file__).with_name("publish_remote.py").read_bytes()
    command = ("cd /srv/pazuani && venv/bin/python -IBu -c "
               f"'import sys; exec(sys.stdin.buffer.read({len(worker)}))'")
    # git config --local 指定 SSH 目标和代理选用的公钥，主机指纹须已核验。
    destination = git("config", "--local", "--get", "pazuani.destination").decode().strip()
    identity = git("config", "--local", "--path", "--get", "pazuani.identity").decode().strip()
    ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ConnectTimeout=15", "-o", "IdentitiesOnly=yes", "-i",
           identity, "--", destination, command]
    sys.exit(subprocess.run(ssh, input=worker + data).returncode)


if __name__ == "__main__":
    main()
