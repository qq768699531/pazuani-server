"""Verify the packaged admin UI without reading the development tree."""

import hashlib
import json
import re
from pathlib import Path


_DIST = Path(__file__).parent / "dist"
_ASSET = re.compile(r'["\']/admin/(assets/[A-Za-z0-9_-]+-[A-Za-z0-9_-]+\.(?:js|css))["\']')


def ensure_frontend():
    error = "后台发布文件缺失或损坏；请在 src/game/admin/frontend 依次运行 npm ci 和 npm run build，再部署完整的 src/game/admin/dist"
    try:
        manifest = json.loads((_DIST / "checksums.json").read_text(encoding="utf-8"))
        assets = set(_ASSET.findall((_DIST / "index.html").read_text(encoding="utf-8")))
        if not all(any(name.endswith(ext) for name in assets) for ext in (".js", ".css")):
            raise RuntimeError(error)
        files = assets | {"index.html", "THIRD_PARTY_NOTICES.txt"}
        actual = {name: hashlib.sha256((_DIST / name).read_bytes()).hexdigest() for name in files}
        if actual != manifest:
            raise RuntimeError(error)
        return sorted(files | {"checksums.json"})
    except (OSError, ValueError) as exc:
        raise RuntimeError(error) from exc
