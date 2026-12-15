"""Prepare the local administration UI without starting another server."""

import re
import hashlib
import shutil
import subprocess
from pathlib import Path


_ROOT = Path(__file__).parent
_FRONTEND = _ROOT / "frontend"
_DIST = _ROOT / "dist"
_ASSET = re.compile(r'["\']/admin/assets/([A-Za-z0-9_-]+-[A-Za-z0-9_-]+\.(?:js|css))["\']')


def _fingerprint():
    files = [_FRONTEND / name for name in ("package.json", "package-lock.json", "vite.config.js", "index.html")]
    files.extend(path for path in (_FRONTEND / "src").rglob("*") if path.is_file())
    digest = hashlib.sha256()
    for path in sorted(files):
        relative = path.relative_to(_FRONTEND).as_posix().encode("utf-8")
        data = path.read_bytes()
        digest.update(len(relative).to_bytes(4, "big") + relative + len(data).to_bytes(8, "big") + data)
    return digest.hexdigest()


def _assets_ready():
    index = _DIST / "index.html"
    if not index.is_file():
        return False
    names = _ASSET.findall(index.read_text(encoding="utf-8"))
    return bool(names) and any(name.endswith(".js") for name in names) and all(
        (_DIST / "assets" / name).is_file() for name in names)


def _ready(fingerprint):
    marker = _DIST / ".source-sha256"
    return _assets_ready() and marker.is_file() and marker.read_text(encoding="ascii") == fingerprint


def ensure_frontend():
    fingerprint = _fingerprint()
    if _ready(fingerprint):
        return
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if not npm:
        raise RuntimeError("后台页面尚未构建；首次启动需要 Node.js 20.19+/22.12+ 和 npm")
    try:
        modules = _FRONTEND / "node_modules"
        lock_hash = hashlib.sha256((_FRONTEND / "package-lock.json").read_bytes()).hexdigest()
        lock_marker = modules / ".admin-lock-sha256"
        if (not (modules / "vite" / "bin" / "vite.js").is_file() or not lock_marker.is_file()
                or lock_marker.read_text(encoding="ascii") != lock_hash):
            subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=_FRONTEND, check=True)
            lock_marker.write_text(lock_hash, encoding="ascii")
        subprocess.run([npm, "run", "build"], cwd=_FRONTEND, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError("后台页面构建失败；检查 Node.js、npm 和依赖下载权限") from error
    if not _assets_ready():
        raise RuntimeError("后台页面构建后缺少必需文件")
    if _fingerprint() != fingerprint:
        raise RuntimeError("后台前端源码在构建时发生变化，请重新启动")
    (_DIST / ".source-sha256").write_text(fingerprint, encoding="ascii")
