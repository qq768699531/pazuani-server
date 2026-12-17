"""Catalog-only editing. Return a download, never a server-side file."""

import base64
import hashlib
import json
import re
import struct
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from . import preview

MAX_BODY = 6 * 1024 * 1024
_REVISION_CACHE = preview._BoundedCache(256, 1024 * 1024)
_RESPONSE_CACHE = preview._BoundedCache(64, 48 * 1024 * 1024)


def _clear_caches():
    _REVISION_CACHE.clear()
    _RESPONSE_CACHE.clear()


def _run_worker(body, source):
    try:
        stdout = preview._resident_call(1, "", len(body).to_bytes(4, "big") + body + source)
    except preview.PreviewError as error:
        if error.code == "decode_limit_exceeded":
            raise subprocess.TimeoutExpired("preview_worker", 20) from error
        return SimpleNamespace(
            returncode=3 if error.code == "decode_guard_unavailable" else 2, stdout=b"")
    return SimpleNamespace(returncode=0, stdout=stdout)


def _unwrap_source(source, metadata):
    if source.startswith(b"UnityFS\0"):
        return source
    if metadata is None:
        raise ValueError("缺少 type-7 元数据")
    a, x, y, z = struct.unpack_from("<4I", source)
    key = y ^ 0x5E8310FA
    start = z ^ (a ^ key)
    if (x ^ key) & 0xFFFF != 7 or not 16 <= start < len(source):
        raise ValueError("资源包包装格式不支持")
    stat = metadata.stat()
    return preview._header(str(metadata), stat.st_size, stat.st_mtime_ns) + source[start:]


def _response_key(identity, metadata_identity, action, payload):
    if action == "inspect":
        return (identity, metadata_identity, action)
    if (not isinstance(payload["id"], str)
            or not re.fullmatch(r"-?[0-9]{1,19}", payload["id"])
            or payload["type"] not in ("TextAsset", "Texture2D")):
        return None
    return (identity, metadata_identity, action, payload["id"], payload["type"])


def _cached_read(path, metadata, payload, body, action):
    for _ in range(2):
        metadata_identity = preview._identity(metadata) if metadata is not None else None
        identity = preview._identity(path)
        if identity is None or not 16 <= identity[3] <= preview._MAX_BUNDLE:
            raise ValueError("资源包大小不支持")
        response_key = _response_key(identity, metadata_identity, action, payload)
        revision = _REVISION_CACHE.get(identity)
        cached_response = _RESPONSE_CACHE.get(response_key) if response_key is not None else None
        if revision is not None and cached_response is not None:
            if action != "inspect" and payload["revision"] != revision:
                raise ValueError("原包已变化，请重新选择")
            return dict(json.loads(cached_response), revision=revision)
        with path.open("rb") as stream:
            source = stream.read(identity[3] + 1)
        if not 16 <= len(source) <= preview._MAX_BUNDLE:
            raise ValueError("资源包大小不支持")
        if preview._identity(path) != identity:
            continue
        if revision is None:
            revision = hashlib.sha256(source).hexdigest()
            _REVISION_CACHE.put(identity, revision, len(revision))
        if action != "inspect" and payload["revision"] != revision:
            raise ValueError("原包已变化，请重新选择")
        if cached_response is not None:
            return dict(json.loads(cached_response), revision=revision)
        source = _unwrap_source(source, metadata)
        result = _run_worker(body, source)
        if result.returncode:
            raise ValueError("无法处理该资源，请检查格式、依赖和进程限制")
        response = json.loads(result.stdout)
        if "error" in response:
            raise ValueError(response["error"])
        if response_key is not None:
            _RESPONSE_CACHE.put(response_key, result.stdout, len(result.stdout))
        return dict(response, revision=revision)
    raise ValueError("原包已变化，请重新选择")


def handle(catalog, metadata, payload, body):
    from resource_catalog import ROOT_PATH

    prefix = ROOT_PATH + "/Android/"
    if not catalog.configured:
        raise ValueError("未配置资源清单")
    action = payload.get("action")
    if action == "list" and set(payload) == {"action"}:
        return {"files": sorted(key[len(prefix):] for key in catalog.files if key.startswith(prefix))}
    fields = {"action", "file"}
    if action in ("preview", "export"):
        fields.update(("id", "type", "revision"))
        if action == "export":
            fields.add("replacement")
    if (action not in ("inspect", "preview", "export") or set(payload) != fields
            or not isinstance(payload["file"], str)):
        raise ValueError("无效的编辑请求")
    path = catalog.files.get(prefix + payload["file"])
    if path is None:
        raise LookupError("资源不在清单中")
    try:
        if path.resolve(strict=True) != path or not path.is_relative_to(catalog.source_root) or not path.is_file():
            raise ValueError("资源路径不可用")
        if action in ("inspect", "preview"):
            return _cached_read(path, metadata, payload, body, action)
        with path.open("rb") as stream:
            source = stream.read(preview._MAX_BUNDLE + 1)
        if not 16 <= len(source) <= preview._MAX_BUNDLE:
            raise ValueError("资源包大小不支持")
        revision = hashlib.sha256(source).hexdigest()
        if payload["revision"] != revision:
            raise ValueError("原包已变化，请重新选择")
        source = _unwrap_source(source, metadata)
        result = _run_worker(body, source)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError("读取或处理资源失败，请检查资源和运行环境") from error
    if result.returncode:
        raise ValueError("无法处理该资源，请检查格式、依赖和进程限制")
    if result.stdout.startswith(b"UnityFS\0") and len(result.stdout) <= preview._MAX_BUNDLE:
        return result.stdout
    response = json.loads(result.stdout)
    if "error" in response:
        raise ValueError(response["error"])
    raise ValueError("导出失败")


def process(data):
    """Called only inside the memory-limited worker."""
    from . import bundle_editor as editor

    end = 4 + int.from_bytes(data[:4], "big")
    request = json.loads(data[4:end])
    source = data[end:]
    header = None
    if not source.startswith(b"UnityFS\0"):
        header, source = source[:29], source[29:]
    try:
        if request["action"] == "inspect":
            assets = editor.inspect_bundle(source, header)
            if len(assets) > 4096:
                raise editor.BundleError("包内对象过多")
            response = {"objects": [{"id": str(a.path_id), "type": a.type, "name": (a.name or "")[:256]}
                                    for a in assets if a.type != "Sprite"]}
        else:
            if not isinstance(request["id"], str) or not re.fullmatch(r"-?[0-9]{1,19}", request["id"]):
                raise editor.BundleError("无效的对象编号")
            key = int(request["id"])
            if request["type"] == "TextAsset":
                if request["action"] == "export":
                    return editor.edit_text(source, key, request["replacement"], header)
                response = {"text": editor.read_text(source, key, header)}
            elif request["type"] == "Texture2D":
                if request["action"] == "export":
                    try:
                        png = base64.b64decode(request["replacement"], validate=True)
                    except (ValueError, TypeError) as error:
                        raise editor.BundleError("无效的 PNG 数据") from error
                    return editor.edit_texture(source, key, png, header)
                png = editor.read_texture(source, key, header)
                if len(png) > editor.MAX_TEXT:
                    raise editor.BundleError("预览图超过 4 MiB")
                response = {"png": base64.b64encode(png).decode("ascii")}
            else:
                raise editor.BundleError("不支持该对象类型")
    except editor.BundleError as error:
        response = {"error": str(error)}
    return json.dumps(response).encode("ascii")
