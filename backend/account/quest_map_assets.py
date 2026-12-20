"""Read v63000 QuestMap TextAssets from the installed resource set."""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import struct

from admin import preview


MAP_IDS = tuple(range(1, 51))
_RUNTIME = Path(__file__).resolve().parents[2] / "runtime"


@dataclass(frozen=True)
class QuestMap:
    width: int
    height: int
    tiles: bytes
    image_numbers: tuple

    def at(self, x, y):
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise IndexError("quest cell outside map")
        return self.tiles[y * self.width + x]


def _parse(data):
    if len(data) < 5:
        raise ValueError("missing quest map header")
    version, width, height = struct.unpack_from("<BHH", data)
    if version != 1 or (width, height) != (128, 128) or len(data) != 5 + width * height:
        raise ValueError("invalid v63000 quest map")
    tiles = data[5:]
    return QuestMap(width, height, tiles, tuple(sorted(set(tiles))))


def load_map(map_id, runtime=_RUNTIME):
    if type(map_id) is not int or map_id not in MAP_IDS:
        raise ValueError("unknown quest map")
    root = Path(runtime).resolve() / "resource"
    path = root / "QuestMap" / f"map_{map_id:03d}.assetbundle"
    if path.resolve() != path or not path.is_file():
        raise LookupError("quest map unavailable")
    stat = path.stat()
    return _load(path, stat.st_size, stat.st_mtime_ns)


@lru_cache(maxsize=len(MAP_IDS))
def _load(path, size, modified_ns):
    import UnityPy
    from fsspec.implementations.memory import MemoryFileSystem

    root = path.parents[1]
    raw, _ = preview._read_bundle(path, size, preview.metadata_path(root.parent, root))
    env = UnityPy.load(raw, fs=MemoryFileSystem(), path="")
    asset, = (obj.read() for obj in env.objects if obj.type.name == "TextAsset")
    if asset.m_Name != path.stem:
        raise ValueError("mismatched quest map")
    return _parse(asset.m_Script.encode("utf-8", "surrogateescape"))
