"""Decode registered original character textures for administration previews."""

import hashlib
import io
import logging
import re
import struct
import subprocess
import sys
import threading
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

try:
    import UnityPy
    from UnityPy.exceptions import TypeTreeError, UnityVersionFallbackError
    _UNITY_ERRORS = (TypeTreeError, UnityVersionFallbackError)
except ImportError as error:
    logging.warning("UnityPy preview dependency unavailable: %s", type(error).__name__)
    UnityPy = None
    _UNITY_ERRORS = ()

try:
    from PIL import Image
except ImportError as error:
    logging.warning("Pillow preview dependency unavailable: %s", type(error).__name__)
    Image = None

_METADATA_HASH = "04c18b7abdcef29b0a999846ad3b9e291e5d21cf017a21364c2de1fbd7c5e586"
_HEADER_HASH = "51ef3a2ff2621fd387cb52ca07547680f803283d68b7b88fc9aa228c48cc02e4"
_HEADER_OFFSET = 0x29A6E8
_MAX_BUNDLE = 16 * 1024 * 1024
_ATLAS_HASH = "fcba7ed4b8880209fa7cc351d5316d59c903e1fbd2fb17704a9d9955453a55e6"
_PREFAB_HASH = "e92b7d296dde170e41118c03e249db22d527780530668fc04262ded7dbcef0cd"
_SPRITE = re.compile(
    r"(?m)^  - name: icon_puzzle(0[1-9]|1[0-9]|20)\r?\n"
    r"    outer:\r?\n      serializedVersion: 2\r?\n"
    r"      x: ([0-9]+)\r?\n      y: ([0-9]+)\r?\n"
    r"      width: ([0-9]+)\r?\n      height: ([0-9]+)\r?$"
)
_HEADER_CACHE_LIMIT = (8, 1024)
_PREVIEW_CACHE_LIMIT = (64, 64 * 1024 * 1024)


class PreviewError(LookupError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class _BoundedCache:
    def __init__(self, max_entries, max_bytes):
        self._lock = threading.Lock()
        self._entries = OrderedDict()
        self._max_entries = max_entries
        self._max_bytes = max_bytes
        self._bytes = 0

    def get(self, key):
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            self._entries.move_to_end(key)
            return entry[0]

    def put(self, key, value, weight):
        if weight < 0 or weight > self._max_bytes:
            return
        with self._lock:
            previous = self._entries.pop(key, None)
            if previous is not None:
                self._bytes -= previous[1]
            while self._entries and (
                    len(self._entries) >= self._max_entries
                    or self._bytes + weight > self._max_bytes):
                _, (_, removed) = self._entries.popitem(last=False)
                self._bytes -= removed
            self._entries[key] = (value, weight)
            self._bytes += weight

    def clear(self):
        with self._lock:
            self._entries.clear()
            self._bytes = 0


_HEADER_CACHE = _BoundedCache(*_HEADER_CACHE_LIMIT)
_PREVIEW_CACHE = _BoundedCache(*_PREVIEW_CACHE_LIMIT)


def _clear_caches():
    _HEADER_CACHE.clear()
    _PREVIEW_CACHE.clear()


def _identity(path):
    if path is None:
        return None
    try:
        stat = Path(path).stat()
    except FileNotFoundError:
        return None
    return (str(Path(path)), stat.st_dev, stat.st_ino, stat.st_size,
            stat.st_mtime_ns, stat.st_ctime_ns)


def _require_dependencies(character=False):
    if Image is None or (character and UnityPy is None):
        raise PreviewError("dependency_missing")


def metadata_path(runtime, resource_root):
    override = Path(runtime).resolve() / "preview-global-metadata.dat"
    if override.exists() or resource_root is None:
        return override
    paired = Path(resource_root) / "il2cpp" / "Metadata" / "global-metadata.dat"
    return paired if paired.resolve() == paired and paired.is_file() else override


def atlas_root(runtime, resource_root):
    del resource_root
    configured = Path(runtime) / "preview-unity-assets-root.txt"
    if configured.exists():
        value = configured.read_text(encoding="utf-8").strip()
        if not value:
            raise ValueError("preview Unity assets root is empty")
        return Path(value)
    return Path(runtime) / "resource"


def _header(path, size, modified_ns):
    key = (str(Path(path)), size, modified_ns, _identity(path))
    cached = _HEADER_CACHE.get(key)
    if cached is not None:
        return cached
    with Path(path).open("rb") as source:
        body = source.read(64 * 1024 * 1024 + 1)
    if len(body) != size:
        raise PreviewError("metadata_mismatch")
    digest = hashlib.sha256(body).hexdigest()
    header = body[_HEADER_OFFSET:_HEADER_OFFSET + 29]
    if digest != _METADATA_HASH or hashlib.sha256(header).hexdigest() != _HEADER_HASH:
        raise PreviewError("metadata_mismatch")
    _HEADER_CACHE.put(key, header, len(header))
    return header


def _decode(path, size, modified_ns, header, expected_name):
    if not 16 <= size <= _MAX_BUNDLE:
        raise ValueError("preview bundle size is unsupported")
    metadata_path_key = str(header) if header is not None else None
    key = (str(Path(path)), size, modified_ns, _identity(path), expected_name,
           metadata_path_key, _identity(header) if header is not None else None)
    cached = _PREVIEW_CACHE.get(key)
    if cached is not None:
        return cached
    with Path(path).open("rb") as source:
        body = source.read(_MAX_BUNDLE + 1)
    if len(body) != size:
        raise ValueError("preview bundle changed while reading")
    if body.startswith(b"UnityFS\0"):
        data = body
    else:
        a, x, y, z = struct.unpack_from("<4I", body)
        key_value = y ^ 0x5E8310FA
        start = z ^ (a ^ key_value)
        if (x ^ key_value) & 0xFFFF != 7 or not 16 <= start < len(body):
            raise ValueError("preview bundle wrapper is unsupported")
        if header is None:
            raise PreviewError("metadata_missing")
        metadata = Path(header)
        if not metadata.is_file() or not metadata.resolve().is_relative_to(metadata.parent.resolve()):
            raise PreviewError("metadata_missing")
        try:
            metadata_stat = metadata.stat()
        except FileNotFoundError as error:
            raise PreviewError("metadata_missing") from error
        if metadata_stat.st_size > 64 * 1024 * 1024:
            raise PreviewError("metadata_mismatch")
        try:
            data = _header(str(metadata), metadata_stat.st_size, metadata_stat.st_mtime_ns) + body[start:]
        except FileNotFoundError as error:
            raise PreviewError("metadata_missing") from error
    png = _run_decoder(data, expected_name)
    _PREVIEW_CACHE.put(key, png, len(png))
    return png


def _run_decoder(data, expected_name):
    try:
        result = subprocess.run(
            [sys.executable, "-P", str(Path(__file__).with_name("preview_worker.py")), expected_name],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=20, check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise PreviewError("decode_limit_exceeded") from error
    if result.returncode == 3:
        raise PreviewError("decode_guard_unavailable")
    if result.returncode != 0:
        raise PreviewError("decode_failed")
    if len(result.stdout) > 4 * 1024 * 1024 or not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
        raise PreviewError("decode_failed")
    return result.stdout


def character_image(catalog, character, kind, metadata):
    if kind not in ("portrait", "avatar"):
        raise LookupError("unknown preview")
    if not catalog.configured:
        raise PreviewError("resource_root_missing")
    model_id = character["model_id"]
    if type(model_id) is not int or model_id < 0:
        raise PreviewError("resource_missing")
    prefix = "No_" if kind == "portrait" else "S_No_"
    folder = "img_character/texture_char" if kind == "portrait" else "img_character_s/texture_char_s"
    name = f"{prefix}{model_id}"
    resource = f"UI/{folder}/{name}.assetbundle"
    from resource_catalog import ROOT_PATH
    key = f"{ROOT_PATH}/Android/{resource}"
    if key not in catalog.files:
        raise PreviewError(catalog.unavailable.get(key, "resource_not_registered"))
    try:
        path = catalog.source_root.joinpath(*resource.split("/"))
        path = path.resolve(strict=True)
        if not path.is_relative_to(catalog.source_root) or not path.is_file():
            raise PreviewError("resource_file_missing")
        _require_dependencies(character=True)
        stat = path.stat()
        return _decode(str(path), stat.st_size, stat.st_mtime_ns,
                       str(metadata) if metadata is not None else None, name)
    except FileNotFoundError as error:
        raise PreviewError("resource_file_missing") from error
    except PreviewError:
        raise
    except ImportError as error:
        logging.warning("Character preview dependency unavailable: %s", type(error).__name__)
        raise PreviewError("dependency_missing") from error
    except (ValueError, OSError, EOFError, struct.error, IndexError, KeyError,
            TypeError, OverflowError, RuntimeError, *_UNITY_ERRORS) as error:
        logging.warning("Character preview decoding failed: %s", type(error).__name__)
        raise PreviewError("decode_failed") from error
    except Exception as error:
        if type(error) is Exception and str(error) == "String not terminated":
            raise PreviewError("decode_failed") from error
        raise


@lru_cache(maxsize=2)
def _icons(root, prefab_size, prefab_modified, atlas_size, atlas_modified):
    del prefab_modified, atlas_modified
    if prefab_size > 1024 * 1024 or atlas_size > _MAX_BUNDLE:
        raise ValueError("special icon source is too large")
    root = Path(root)
    prefab = (root / "GameObject" / "UI_common_2.prefab").read_bytes()
    atlas = (root / "Texture2D" / "UI_common_2.png").read_bytes()
    if (len(prefab) != prefab_size or len(atlas) != atlas_size
            or hashlib.sha256(prefab).hexdigest() != _PREFAB_HASH
            or hashlib.sha256(atlas).hexdigest() != _ATLAS_HASH):
        raise ValueError("special icon atlas does not match the verified source")
    matches = _SPRITE.findall(prefab.decode("utf-8"))
    if len(matches) != 20 or {int(row[0]) for row in matches} != set(range(1, 21)):
        raise ValueError("special icon sprite definitions are incomplete")
    images = {}
    with Image.open(io.BytesIO(atlas)) as source:
        if source.format != "PNG" or source.size != (2048, 2048) or source.mode != "RGBA":
            raise ValueError("special icon atlas format is unsupported")
        for number, x, y, width, height in matches:
            x, y, width, height = map(int, (x, y, width, height))
            if not (0 < width <= 256 and 0 < height <= 256
                    and x + width <= source.width and y + height <= source.height):
                raise ValueError("special icon rectangle is invalid")
            output = io.BytesIO()
            source.crop((x, y, x + width, y + height)).save(output, format="PNG")
            images[int(number) - 1] = output.getvalue()
    return images


@lru_cache(maxsize=128)
def _tint(image, attribute):
    colors = ((1, 0, 0), (0, 1, 1), (0, 1, 0), (1, 1, 0), (1, 0, 1))
    color = colors[attribute] if 0 <= attribute < len(colors) else (1, 0.35, 1)
    with Image.open(io.BytesIO(image)) as source:
        red, green, blue, alpha = source.convert("RGBA").split()
        channels = [channel.point(lambda value: round(value * factor))
                    for channel, factor in zip((red, green, blue), color)]
        result = Image.merge("RGBA", (*channels, alpha))
        output = io.BytesIO()
        result.save(output, format="PNG")
        return output.getvalue()


def special_icon(root, type_index, attribute):
    if type(type_index) is not int or type_index not in range(20):
        raise LookupError("special type not found")
    if type(attribute) is not int or not -(2 ** 31) <= attribute < 2 ** 31:
        raise ValueError("invalid character attribute")
    if root is None:
        raise PreviewError("atlas_missing")
    root = Path(root).resolve()
    prefab = (root / "GameObject" / "UI_common_2.prefab").resolve()
    atlas = (root / "Texture2D" / "UI_common_2.png").resolve()
    if (not prefab.is_relative_to(root) or not atlas.is_relative_to(root)
            or not prefab.is_file() or not atlas.is_file()):
        raise PreviewError("atlas_missing")
    _require_dependencies()
    try:
        prefab_stat, atlas_stat = prefab.stat(), atlas.stat()
        original = _icons(str(root), prefab_stat.st_size, prefab_stat.st_mtime_ns,
                          atlas_stat.st_size, atlas_stat.st_mtime_ns)[type_index]
        return _tint(original, attribute)
    except ImportError as error:
        logging.warning("Special icon dependency unavailable: %s", type(error).__name__)
        raise PreviewError("dependency_missing") from error
    except (ValueError, OSError, EOFError, IndexError, KeyError, TypeError, OverflowError, RuntimeError) as error:
        logging.warning("Special icon decoding failed: %s", type(error).__name__)
        raise PreviewError("atlas_invalid") from error
