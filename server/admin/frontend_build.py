"""Validate shipped frontend assets; never install or build during service startup."""

import re
import hashlib
from pathlib import Path


_ROOT = Path(__file__).parent
_FRONTEND = _ROOT / "frontend"
_DIST = _ROOT / "dist"
_ASSET = re.compile(r'["\']/admin/assets/([A-Za-z0-9_-]+-[A-Za-z0-9_-]+\.(?:js|css))["\']')


def _fingerprint():
    files = [_FRONTEND / name for name in ("package.json", "package-lock.json", "vite.config.js", "index.html")]
    files.extend(path for path in (_FRONTEND / "src").rglob("*") if path.is_file())
    files.extend(path for path in (_FRONTEND / "public").rglob("*") if path.is_file())
    digest = hashlib.sha256()
    for path in sorted(files, key=lambda value: value.relative_to(_FRONTEND).as_posix()):
        relative = path.relative_to(_FRONTEND).as_posix().encode("utf-8")
        data = path.read_bytes().replace(b"\r\n", b"\n")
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
    raise RuntimeError("后台发布文件缺失或与源码不符；部署完整 server 目录，开发者修改前端后须运行 npm run build")


def stamp_release():
    if not _assets_ready():
        raise RuntimeError("后台页面构建后缺少必需文件")
    (_DIST / ".source-sha256").write_text(_fingerprint(), encoding="ascii")


if __name__ == "__main__":
    stamp_release()
