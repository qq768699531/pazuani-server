"""Read and rebuild the Event bundles consumed by the client."""

from functools import lru_cache

from resources.resource_catalog import ROOT_PATH
from . import preview


def source(catalog, event, kind):
    name = f"{kind}_Event_{event:06d}"
    path = catalog.files.get(f"{ROOT_PATH}/Android/Event/{kind}/{name}.assetbundle")
    if not path:
        raise LookupError("missing bundle")
    path = path.resolve(strict=True)
    if not path.is_relative_to(catalog.source_root):
        raise LookupError("invalid bundle path")
    stat = path.stat()
    return path, stat.st_size, stat.st_mtime_ns


def text(source, header):
    path, size, _ = source
    if preview.UnityPy is None:
        raise LookupError("missing UnityPy")
    data, _ = preview._read_bundle(path, size, header)
    bundle = preview.UnityPy.load(data)
    asset, = [obj.read() for obj in bundle.objects if obj.type.name == "TextAsset"]
    if asset.m_Name != path.stem.split("_", 1)[1]:
        raise ValueError("unexpected text asset")
    return asset.m_Script.lstrip("\ufeff")


@lru_cache(maxsize=16)
def _rewrite(source, header, content):
    path, size, _ = source
    data, prefix = preview._read_bundle(path, size, header)
    env = preview.UnityPy.load(data)
    asset, = [o.read() for o in env.objects if o.type.name == "TextAsset"]
    asset.m_Script = ("\ufeff" if asset.m_Script.startswith("\ufeff") else "") + content
    asset.save()
    output = env.file.save()
    check, = [o.read() for o in preview.UnityPy.load(output).objects if o.type.name == "TextAsset"]
    if check.m_Script != asset.m_Script or (prefix and output[:29] != data[:29]):
        raise ValueError("剧情文本资源校验失败")
    return prefix + output[29:] if prefix else output


def bundle(catalog, event, kind, changes):
    script = changes.get("scripts", {}).get(str(event))
    if script:
        root = catalog.source_root
        return _rewrite(source(catalog, event, kind), preview.metadata_path(root.parent, root), script[kind])
