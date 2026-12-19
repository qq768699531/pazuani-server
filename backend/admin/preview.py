"""Decode registered original character textures for administration previews."""

import hashlib
import io
import logging
import queue
import re
import struct
import subprocess
import sys
import threading
from collections import OrderedDict
from dataclasses import dataclass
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
_ATTRIBUTE_SPRITES = ("mark_honoo", "mark_koori", "mark_arashi", "mark_sei", "mark_ma")
_SPRITE = re.compile(
    r"(?m)^  - name: (icon_puzzle(?:0[1-9]|1[0-9]|20)|mark_honoo|mark_koori|mark_arashi|mark_sei|mark_ma)\r?\n"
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


_RESIDENT_START_TIMEOUT = 20
_RESIDENT_TIMEOUT = 20
_RESIDENT_MAX_FRAME = 24 * 1024 * 1024
_RESIDENT_MANAGER_LOCK = threading.Lock()
_RESIDENT_WORKER = None


def _read_exact(stream, size):
    chunks = []
    remaining = size
    while remaining:
        chunk = stream.read(remaining)
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return chunks[0] if len(chunks) == 1 else b"".join(chunks)


class _ResidentWorker:
    def __init__(self, command=None):
        self._command = command
        self._lock = threading.Lock()
        self._process = None
        self._reader = None
        self._responses = None

    @staticmethod
    def _reader_loop(process, responses):
        try:
            while True:
                header = _read_exact(process.stdout, 4)
                if header is None:
                    break
                length = int.from_bytes(header, "big")
                if not 1 <= length <= _RESIDENT_MAX_FRAME:
                    break
                body = _read_exact(process.stdout, length)
                if body is None:
                    break
                responses.put(("frame", body[0], body[1:]))
        except (OSError, ValueError):
            pass
        finally:
            try:
                code = process.wait(timeout=2)
            except (subprocess.TimeoutExpired, OSError):
                code = process.poll()
            responses.put(("exit", code, b""))

    def _stop_locked(self):
        process, reader = self._process, self._reader
        self._process = None
        self._reader = None
        self._responses = None
        if process is not None:
            try:
                if process.stdin is not None:
                    process.stdin.close()
            except OSError:
                pass
            if process.poll() is None:
                try:
                    process.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    try:
                        process.terminate()
                    except OSError:
                        pass
                    try:
                        process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        try:
                            process.kill()
                        except OSError:
                            pass
                        try:
                            process.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            pass
            for stream in (process.stdout, process.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass
        if reader is not None:
            reader.join(timeout=1)

    def _start_locked(self):
        if self._process is not None and self._process.poll() is None and self._responses is not None:
            return
        self._stop_locked()
        command = self._command or [
            sys.executable, "-P", str(Path(__file__).with_name("preview_worker.py")), "--resident"]
        responses = queue.Queue()
        try:
            process = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, bufsize=0)
        except OSError as error:
            raise PreviewError("decode_failed") from error
        reader = threading.Thread(target=self._reader_loop, args=(process, responses), daemon=True)
        reader.start()
        self._process, self._reader, self._responses = process, reader, responses
        try:
            item = responses.get(timeout=_RESIDENT_START_TIMEOUT)
        except queue.Empty:
            self._stop_locked()
            raise PreviewError("decode_limit_exceeded") from None
        if item[0] == "frame" and item[1] == 0 and item[2] == b"":
            return
        code = item[1] if item[0] == "exit" else None
        self._stop_locked()
        if code == 3:
            raise PreviewError("decode_guard_unavailable")
        raise PreviewError("decode_failed")

    def start(self):
        with self._lock:
            self._start_locked()

    def call(self, opcode, name, data, timeout=None):
        with self._lock:
            self._start_locked()
            name_bytes = name.encode("utf-8") if name else b""
            if len(name_bytes) > 65535:
                raise PreviewError("decode_failed")
            body = bytes((opcode,)) + len(name_bytes).to_bytes(2, "big") + name_bytes + data
            if len(body) > _RESIDENT_MAX_FRAME:
                raise PreviewError("decode_failed")
            process = self._process
            try:
                process.stdin.write(len(body).to_bytes(4, "big") + body)
                process.stdin.flush()
            except (OSError, ValueError) as error:
                self._stop_locked()
                raise PreviewError("decode_failed") from error
            responses = self._responses
            try:
                item = responses.get(timeout=_RESIDENT_TIMEOUT if timeout is None else timeout)
            except queue.Empty:
                self._stop_locked()
                raise PreviewError("decode_limit_exceeded") from None
            if item[0] != "frame":
                code = item[1] if len(item) > 1 else None
                self._stop_locked()
                if code == 3:
                    raise PreviewError("decode_guard_unavailable")
                raise PreviewError("decode_failed")
            status, payload = item[1], item[2]
            if status != 0:
                self._stop_locked()
                raise PreviewError("decode_failed")
            return payload

    def close(self):
        with self._lock:
            self._stop_locked()


def _resident_worker():
    global _RESIDENT_WORKER
    with _RESIDENT_MANAGER_LOCK:
        if _RESIDENT_WORKER is None:
            _RESIDENT_WORKER = _ResidentWorker()
        return _RESIDENT_WORKER


def prewarm(metadata=None):
    if Image is None or UnityPy is None:
        return
    if metadata is not None:
        try:
            metadata = Path(metadata)
            stat = metadata.stat()
            if stat.st_size <= 64 * 1024 * 1024:
                _header(str(metadata), stat.st_size, stat.st_mtime_ns)
        except (OSError, PreviewError):
            pass
    try:
        _resident_worker().start()
    except PreviewError:
        pass


def shutdown():
    global _RESIDENT_WORKER
    with _RESIDENT_MANAGER_LOCK:
        worker = _RESIDENT_WORKER
        _RESIDENT_WORKER = None
    if worker is not None:
        worker.close()


def _resident_call(opcode, name, data, timeout=None):
    return _resident_worker().call(opcode, name, data, timeout)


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
    if not 0 <= size <= 64 * 1024 * 1024:
        raise PreviewError("metadata_mismatch")
    with Path(path).open("rb") as source:
        body = source.read(size + 1)
    if len(body) != size:
        raise PreviewError("metadata_mismatch")
    digest = hashlib.sha256(body).hexdigest()
    header = body[_HEADER_OFFSET:_HEADER_OFFSET + 29]
    if digest != _METADATA_HASH or hashlib.sha256(header).hexdigest() != _HEADER_HASH:
        raise PreviewError("metadata_mismatch")
    _HEADER_CACHE.put(key, header, len(header))
    return header


def _decode(path, size, modified_ns, header, expected_name):
    metadata_path_key = str(header) if header is not None else None
    key = (str(Path(path)), size, modified_ns, _identity(path), expected_name,
           metadata_path_key, _identity(header) if header is not None else None)
    cached = _PREVIEW_CACHE.get(key)
    if cached is not None:
        return cached
    data, _ = _read_bundle(path, size, header)
    png = _run_decoder(data, expected_name)
    _PREVIEW_CACHE.put(key, png, len(png))
    return png


def _read_bundle(path, size, header):
    if not 16 <= size <= _MAX_BUNDLE:
        raise ValueError("preview bundle size is unsupported")
    with Path(path).open("rb") as source:
        body = source.read(size + 1)
    if len(body) != size:
        raise ValueError("preview bundle changed while reading")
    if body.startswith(b"UnityFS\0"):
        return body, b""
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
    return data, body[:start]


@dataclass(frozen=True)
class GeneratedAvatar:
    bundle: bytes
    png: bytes

    def read_bytes(self):
        return self.bundle


def generate_avatar(path, model, metadata):
    """Test compatibility. Validate the rebuilt Unity asset before publishing it."""
    _require_dependencies(character=True)
    data, prefix = _read_bundle(path, path.stat().st_size, metadata)
    bundle = _resident_call(1, f"No_{model}", data)
    if not bundle.startswith(b"UnityFS\0") or len(bundle) > _MAX_BUNDLE:
        raise PreviewError("invalid_avatar_bundle")
    png = _run_decoder(bundle, f"S_No_{model}")
    if prefix:
        # Keep the supplied v63000 framing and shared header unchanged.
        if bundle[:29] != data[:29]:
            raise PreviewError("metadata_mismatch")
        bundle = prefix + bundle[29:]
    return GeneratedAvatar(bundle, png)


def _run_decoder(data, expected_name):
    result = _resident_call(0, expected_name, data)
    if len(result) > 4 * 1024 * 1024 or not result.startswith(b"\x89PNG\r\n\x1a\n"):
        raise PreviewError("decode_failed")
    return result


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
    asset = catalog.files[key]
    if isinstance(asset, GeneratedAvatar):
        return asset.png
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
    expected = {f"icon_puzzle{number:02d}" for number in range(1, 21)} | set(_ATTRIBUTE_SPRITES)
    if len(matches) != len(expected) or {row[0] for row in matches} != expected:
        raise ValueError("atlas sprite definitions are incomplete")
    images = {}
    with Image.open(io.BytesIO(atlas)) as source:
        if source.format != "PNG" or source.size != (2048, 2048) or source.mode != "RGBA":
            raise ValueError("special icon atlas format is unsupported")
        for name, x, y, width, height in matches:
            x, y, width, height = map(int, (x, y, width, height))
            if not (0 < width <= 256 and 0 < height <= 256
                    and x + width <= source.width and y + height <= source.height):
                raise ValueError("special icon rectangle is invalid")
            output = io.BytesIO()
            source.crop((x, y, x + width, y + height)).save(output, format="PNG")
            images[name] = output.getvalue()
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


def _atlas_files(root):
    root = Path(root).resolve()
    prefab = (root / "GameObject" / "UI_common_2.prefab").resolve()
    atlas = (root / "Texture2D" / "UI_common_2.png").resolve()
    if (not prefab.is_relative_to(root) or not atlas.is_relative_to(root)
            or not prefab.is_file() or not atlas.is_file()):
        raise PreviewError("atlas_missing")
    return root, prefab, atlas


def special_icon(root, type_index, attribute):
    if type(type_index) is not int or type_index not in range(20):
        raise LookupError("special type not found")
    if type(attribute) is not int or not -(2 ** 31) <= attribute < 2 ** 31:
        raise ValueError("invalid character attribute")
    if root is None:
        raise PreviewError("atlas_missing")
    root, prefab, atlas = _atlas_files(root)
    _require_dependencies()
    try:
        prefab_stat, atlas_stat = prefab.stat(), atlas.stat()
        original = _icons(str(root), prefab_stat.st_size, prefab_stat.st_mtime_ns,
                          atlas_stat.st_size, atlas_stat.st_mtime_ns)[f"icon_puzzle{type_index + 1:02d}"]
        return _tint(original, attribute)
    except ImportError as error:
        logging.warning("Special icon dependency unavailable: %s", type(error).__name__)
        raise PreviewError("dependency_missing") from error
    except (ValueError, OSError, EOFError, IndexError, KeyError, TypeError, OverflowError, RuntimeError) as error:
        logging.warning("Special icon decoding failed: %s", type(error).__name__)
        raise PreviewError("atlas_invalid") from error


def attribute_icon(root, attribute):
    if type(attribute) is not int or attribute not in range(len(_ATTRIBUTE_SPRITES)):
        raise LookupError("attribute not found")
    if root is None:
        raise PreviewError("atlas_missing")
    root, prefab, atlas = _atlas_files(root)
    _require_dependencies()
    try:
        prefab_stat, atlas_stat = prefab.stat(), atlas.stat()
        return _icons(str(root), prefab_stat.st_size, prefab_stat.st_mtime_ns,
                      atlas_stat.st_size, atlas_stat.st_mtime_ns)[_ATTRIBUTE_SPRITES[attribute]]
    except ImportError as error:
        logging.warning("Attribute icon dependency unavailable: %s", type(error).__name__)
        raise PreviewError("dependency_missing") from error
    except (ValueError, OSError, EOFError, IndexError, KeyError, TypeError, OverflowError, RuntimeError) as error:
        logging.warning("Attribute icon decoding failed: %s", type(error).__name__)
        raise PreviewError("atlas_invalid") from error
