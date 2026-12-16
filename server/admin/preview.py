"""Decode registered original character textures for administration previews."""

import hashlib
import io
import logging
import re
import struct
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
_MAX_IMAGE = 4096 * 4096
_MAX_PNG = 4 * 1024 * 1024
_ATLAS_HASH = "fcba7ed4b8880209fa7cc351d5316d59c903e1fbd2fb17704a9d9955453a55e6"
_PREFAB_HASH = "e92b7d296dde170e41118c03e249db22d527780530668fc04262ded7dbcef0cd"
_ASSETS = Path(__file__).parent / "assets"
_REGISTERED = re.compile(
    r"UI/(?:img_character/texture_char/No_|img_character_s/texture_char_s/S_No_)[0-9]+\.assetbundle",
    re.ASCII,
)
_SPRITE = re.compile(
    r"(?m)^  - name: icon_puzzle(0[1-9]|1[0-9]|20)\r?\n"
    r"    outer:\r?\n      serializedVersion: 2\r?\n"
    r"      x: ([0-9]+)\r?\n      y: ([0-9]+)\r?\n"
    r"      width: ([0-9]+)\r?\n      height: ([0-9]+)\r?$"
)


class PreviewError(LookupError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _require_dependencies(character=False):
    if Image is None or (character and UnityPy is None):
        raise PreviewError("dependency_missing")


class PreviewCatalog:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.configured = self.root.is_dir() and (self.root / "registered.txt").is_file()
        self.registered = set()
        if self.configured:
            manifest = self.root / "registered.txt"
            if not manifest.resolve().is_relative_to(self.root) or manifest.stat().st_size > 1024 * 1024:
                raise ValueError("invalid preview asset manifest")
            lines = manifest.read_text(encoding="ascii").splitlines()
            if any(not _REGISTERED.fullmatch(line) for line in lines):
                raise ValueError("invalid preview asset manifest")
            self.registered = set(lines)

    def find(self, name):
        if name not in self.registered:
            return None
        path = self.root.joinpath(*name.split("/")).resolve()
        return path if path.is_relative_to(self.root) and path.is_file() else None


def local_catalog():
    root = _ASSETS.resolve()
    if not root.is_relative_to(_ASSETS.parent.resolve()):
        raise ValueError("preview assets outside admin directory")
    return PreviewCatalog(root)


def metadata_path(runtime, resource_root):
    configured = Path(runtime) / "preview-metadata-path.txt"
    if configured.exists():
        value = configured.read_text(encoding="utf-8").strip()
        if not value:
            raise ValueError("preview metadata path is empty")
        return Path(value)
    del resource_root
    root = _ASSETS.resolve()
    path = (root / "global-metadata.dat").resolve()
    return path if path.is_relative_to(root) else None


def atlas_root(runtime, resource_root):
    configured = Path(runtime) / "preview-unity-assets-root.txt"
    if configured.exists():
        value = configured.read_text(encoding="utf-8").strip()
        if not value:
            raise ValueError("preview Unity assets root is empty")
        return Path(value)
    del resource_root
    return _ASSETS


@lru_cache(maxsize=2)
def _header(path, size, modified_ns):
    del size, modified_ns
    with Path(path).open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        source.seek(_HEADER_OFFSET)
        header = source.read(29)
    if digest != _METADATA_HASH or hashlib.sha256(header).hexdigest() != _HEADER_HASH:
        raise PreviewError("metadata_mismatch")
    return header


@lru_cache(maxsize=16)
def _decode(path, size, modified_ns, header, expected_name):
    del modified_ns
    if not 16 <= size <= _MAX_BUNDLE:
        raise ValueError("preview bundle size is unsupported")
    with Path(path).open("rb") as source:
        body = source.read(_MAX_BUNDLE + 1)
    if len(body) != size:
        raise ValueError("preview bundle changed while reading")
    a, x, y, z = struct.unpack_from("<4I", body)
    key = y ^ 0x5E8310FA
    start = z ^ (a ^ key)
    if (x ^ key) & 0xFFFF != 7 or not 16 <= start < len(body):
        raise ValueError("preview bundle wrapper is unsupported")
    environment = UnityPy.load(header + body[start:])
    matches = []
    for obj in environment.objects:
        if obj.type.name == "Texture2D":
            texture = obj.read()
            if texture.m_Name == expected_name:
                matches.append(texture)
    if len(matches) != 1:
        raise ValueError("preview texture is missing or ambiguous")
    texture = matches[0]
    if (not 0 < texture.m_Width <= 4096 or not 0 < texture.m_Height <= 4096
            or texture.m_Width * texture.m_Height > _MAX_IMAGE):
        raise ValueError("preview texture dimensions are unsupported")
    if texture.m_StreamData.size or texture.m_StreamData.path:
        raise ValueError("streamed preview textures are unsupported")
    output = io.BytesIO()
    texture.image.save(output, format="PNG")
    result = output.getvalue()
    if len(result) > _MAX_PNG:
        raise ValueError("preview image is too large")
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
    path = catalog.find(resource)
    if path is None:
        raise PreviewError("resource_missing")
    if metadata is None or not Path(metadata).is_file():
        raise PreviewError("metadata_missing")
    _require_dependencies(character=True)
    metadata = Path(metadata)
    try:
        metadata_stat, stat = metadata.stat(), path.stat()
        header = _header(str(metadata), metadata_stat.st_size, metadata_stat.st_mtime_ns)
        return _decode(str(path), stat.st_size, stat.st_mtime_ns, header, name)
    except PreviewError:
        raise
    except ImportError as error:
        logging.warning("Character preview dependency unavailable: %s", type(error).__name__)
        raise PreviewError("dependency_missing") from error
    except (ValueError, OSError, EOFError, struct.error, IndexError, KeyError,
            TypeError, OverflowError, RuntimeError, *_UNITY_ERRORS) as error:
        logging.warning("Character preview decoding failed: %s", type(error).__name__)
        raise PreviewError("decode_failed") from error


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
