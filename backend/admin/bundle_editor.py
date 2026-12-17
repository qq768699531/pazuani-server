"""Offline inspection and conservative editing of existing single-file Unity bundles.

Outputs are ordinary UnityFS bytes, not the game's type-7 wrapper.
"""

import hashlib
import io
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

import UnityPy
from fsspec.implementations.memory import MemoryFileSystem
from PIL import Image, UnidentifiedImageError

from . import preview


MAX_BUNDLE = 16 * 1024 * 1024
MAX_IMAGE = 4096 * 4096
MAX_TEXT = 4 * 1024 * 1024
_OUTPUT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,123}\.assetbundle\Z", re.ASCII)


class BundleError(ValueError):
    pass


@dataclass(frozen=True)
class AssetInfo:
    path_id: int
    type: str
    name: str


def _environment(source, header):
    if not isinstance(source, bytes) or not 16 <= len(source) <= MAX_BUNDLE:
        raise BundleError("bundle size or type is unsupported")
    if source.startswith(b"UnityFS\0"):
        data = source
    else:
        if not isinstance(header, bytes) or hashlib.sha256(header).hexdigest() != preview._HEADER_HASH:
            raise BundleError("matching verified metadata header required")
        a, x, y, z = struct.unpack_from("<4I", source)
        key = y ^ 0x5E8310FA
        start = z ^ (a ^ key)
        if (x ^ key) & 0xFFFF != 7 or not 16 <= start < len(source):
            raise BundleError("unsupported bundle wrapper")
        data = header + source[start:]
    try:
        env = UnityPy.load(data, fs=MemoryFileSystem(), path="")
        bundle = env.file
        if (bundle is None or getattr(bundle, "signature", None) != "UnityFS"
                or len(bundle.files) != 1):
            raise BundleError("only single-file UnityFS bundles are supported")
        objects = list(env.objects)
        if len({obj.path_id for obj in objects}) != len(objects):
            raise BundleError("ambiguous object identifiers")
        return env, objects
    except BundleError:
        raise
    except (ValueError, EOFError, OSError, IndexError, KeyError, TypeError, struct.error,
            RuntimeError, *preview._UNITY_ERRORS) as error:
        raise BundleError("bundle could not be decoded") from error
    except Exception as error:
        if type(error) is Exception and str(error) == "String not terminated":
            raise BundleError("bundle could not be decoded") from error
        raise


def inspect_bundle(source, header=None):
    _, objects = _environment(source, header)
    result = []
    for obj in objects:
        if obj.type.name in ("Texture2D", "TextAsset", "Sprite"):
            result.append(AssetInfo(obj.path_id, obj.type.name, obj.peek_name()))
    return result


def parse_bundle(source, header=None):
    """Parse a bounded single-file UnityFS (or verified type-7 wrapper) package."""
    return inspect_bundle(source, header)


def read_object(source, path_id, kind, header=None):
    """Read a supported TextAsset or Texture2D object as text or PNG bytes."""
    if kind == "TextAsset":
        return read_text(source, path_id, header)
    if kind == "Texture2D":
        return read_texture(source, path_id, header)
    raise BundleError("unsupported object type")


def package_modified(source, path_id, kind, replacement, header=None):
    """Apply one explicit replacement and return a verified ordinary UnityFS bundle."""
    if kind == "TextAsset":
        return edit_text(source, path_id, replacement, header)
    if kind == "Texture2D":
        return edit_texture(source, path_id, replacement, header)
    raise BundleError("unsupported object type")


def _object(objects, path_id, kind):
    if type(path_id) is not int:
        raise BundleError("object identifier must be an integer")
    matches = [obj for obj in objects if obj.path_id == path_id and obj.type.name == kind]
    if len(matches) != 1:
        raise BundleError("object identifier and type not found")
    return matches[0]


def _save(env, objects, changed):
    original = {obj.path_id: (obj.type.name, obj.get_raw_data()) for obj in objects}
    try:
        output = env.file.save(packer="original")
        if len(output) > MAX_BUNDLE:
            raise BundleError("edited bundle is too large")
        _, reread = _environment(output, None)
        current = {obj.path_id: (obj.type.name, obj.get_raw_data()) for obj in reread}
        if (current.keys() != original.keys() or current[changed][0] != original[changed][0] or any(
                current[key] != value for key, value in original.items() if key != changed)):
            raise BundleError("unmodified objects were not preserved")
        return output, reread
    except BundleError:
        raise
    except (ValueError, EOFError, OSError, IndexError, KeyError, TypeError, struct.error,
            RuntimeError, *preview._UNITY_ERRORS) as error:
        raise BundleError("edited bundle could not be verified") from error


def read_text(source, path_id, header=None):
    _, objects = _environment(source, header)
    data = _object(objects, path_id, "TextAsset").read().m_Script
    try:
        raw = data.encode("utf-8", "surrogateescape")
        text = raw.decode("utf-8")
    except UnicodeError as error:
        raise BundleError("text asset is not UTF-8") from error
    if len(raw) > MAX_TEXT or "\0" in text:
        raise BundleError("text asset is binary or too large")
    return text


def edit_text(source, path_id, text, header=None):
    if not isinstance(text, str) or "\0" in text:
        raise BundleError("replacement must be UTF-8 text without NUL")
    try:
        encoded = text.encode("utf-8")
    except UnicodeError as error:
        raise BundleError("replacement must be valid UTF-8") from error
    if len(encoded) > MAX_TEXT:
        raise BundleError("replacement text is too large")
    read_text(source, path_id, header)
    env, objects = _environment(source, header)
    data = _object(objects, path_id, "TextAsset").read()
    data.m_Script = text
    data.save()
    output, reread = _save(env, objects, path_id)
    if _object(reread, path_id, "TextAsset").read().m_Script != text:
        raise BundleError("replacement text did not round-trip")
    return output


def read_texture(source, path_id, header=None):
    _, objects = _environment(source, header)
    texture = _object(objects, path_id, "Texture2D").read()
    if (texture.m_StreamData and (texture.m_StreamData.size or texture.m_StreamData.path)):
        raise BundleError("streamed textures are unsupported")
    if not (0 < texture.m_Width <= 4096 and 0 < texture.m_Height <= 4096
            and texture.m_Width * texture.m_Height <= MAX_IMAGE):
        raise BundleError("texture dimensions are unsupported")
    output = io.BytesIO()
    texture.image.convert("RGBA").save(output, format="PNG")
    return output.getvalue()


def edit_texture(source, path_id, png, header=None):
    if not isinstance(png, bytes) or len(png) > MAX_TEXT:
        raise BundleError("PNG size or type is unsupported")
    try:
        with Image.open(io.BytesIO(png)) as image:
            if (image.format != "PNG" or image.is_animated or max(image.size) > 4096
                    or image.width * image.height > MAX_IMAGE):
                raise BundleError("replacement must be a bounded PNG")
            image.load()
            replacement = image.convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise BundleError("replacement PNG is invalid") from error
    env, objects = _environment(source, header)
    if (sum(obj.type.name == "Texture2D" for obj in objects) != 1
            or any(obj.type.name not in ("Texture2D", "AssetBundle") for obj in objects)):
        raise BundleError("shared textures, sprites and atlases are not supported")
    texture = _object(objects, path_id, "Texture2D").read()
    if texture.m_StreamData and (texture.m_StreamData.size or texture.m_StreamData.path):
        raise BundleError("streamed textures are unsupported")
    if replacement.size != (texture.m_Width, texture.m_Height):
        raise BundleError("replacement dimensions must match the original")
    if texture.m_MipCount not in (None, 1) or texture.m_MipMap:
        raise BundleError("textures with mipmaps are unsupported")
    texture.set_image(replacement, target_format=4, mipmap_count=1)
    texture.save()
    output, reread = _save(env, objects, path_id)
    restored = _object(reread, path_id, "Texture2D").read().image.convert("RGBA")
    if restored.size != replacement.size or restored.tobytes() != replacement.tobytes():
        raise BundleError("replacement RGBA pixels did not round-trip")
    return output


def write_new_output(output_dir, filename, data, source_path=None):
    if not isinstance(filename, str) or not _OUTPUT_NAME.fullmatch(filename):
        raise BundleError("output filename must be a plain .assetbundle filename")
    if not isinstance(data, bytes) or not 16 <= len(data) <= MAX_BUNDLE:
        raise BundleError("output bundle size or type is unsupported")
    directory = Path(output_dir).resolve(strict=True)
    if not directory.is_dir():
        raise BundleError("output directory must already exist")
    target = directory / filename
    if source_path is not None:
        source = Path(source_path).resolve(strict=True)
        if target.resolve(strict=False) == source:
            raise BundleError("output must not replace the source bundle")
    created = False
    try:
        with target.open("xb") as destination:
            created = True
            destination.write(data)
            destination.flush()
            os.fsync(destination.fileno())
    except FileExistsError as error:
        raise BundleError("output already exists; choose another filename") from error
    except OSError as error:
        if created:
            target.unlink(missing_ok=True)
        raise BundleError("output could not be saved") from error
    return target
