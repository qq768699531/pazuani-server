"""Test-compatible avatar framing for reviewed v63000 portrait resources only.

Coordinates are (center x, center y, diameter) on the 144-unit square used
for the review sheet. Keys identify model resources, never book numbers.
"""

from functools import lru_cache
import hashlib
import json
import logging
import os
from pathlib import Path
import tempfile


CROPS = {
    4916: (77, 62, 85),
    4917: (86, 63, 87),
    4918: (75, 78, 127),
    4919: (71, 87, 71),
    5045: (73, 67, 71),
    5046: (73, 67, 71),
    5047: (73, 67, 71),
    5057: (74, 121, 64),
    5058: (69, 111, 92),
    5060: (70, 111, 86),
    5061: (74, 116, 82),
    10000: (78, 84, 58),
    10001: (78, 84, 58),
    10002: (75, 70, 62),
    10003: (74, 72, 62),
    10004: (79, 67, 70),
    10005: (79, 67, 70),
    10006: (80, 73, 87),
    10007: (86, 71, 65),
    10008: (88, 58, 68),
    10009: (77, 55, 74),
    10010: (66, 84, 64),
    10011: (81, 81, 76),
    10012: (78, 68, 66),
    10013: (71, 87, 70),
    10014: (72, 94, 59),
    10015: (68, 82, 77),
    10016: (71, 67, 67),
    10017: (77, 76, 56),
    10018: (86, 106, 72),
    10019: (81, 110, 76),
    10020: (75, 82, 70),
    10021: (90, 96, 80),
    10022: (74, 71, 54),
    10023: (74, 71, 54),
    10024: (82, 68, 86),
    10025: (80, 88, 89),
    10026: (82, 68, 88),
    10027: (83, 79, 65),
    10028: (71, 74, 92),
    10029: (72, 68, 92),
    10030: (72, 68, 92),
    10031: (76, 84, 105),
    10032: (64, 72, 62),
    10033: (85, 84, 60),
    10034: (72, 51, 83),
    10035: (73, 88, 102),
    10036: (67, 52, 57),
    10037: (71, 68, 59),
    10038: (73, 83, 66),
    10039: (81, 89, 84),
    10040: (74, 80, 95),
    10041: (72, 109, 96),
    10042: (72, 81, 130),
    10043: (77, 83, 56),
    10044: (93, 57, 73),
    10045: (72, 71, 82),
    10046: (74, 46, 75),
    10047: (75, 90, 88),
    10048: (72, 77, 80),
    10049: (72, 89, 141),
    10050: (70, 78, 69),
    10051: (68, 61, 71),
    10052: (77, 61, 77),
    10053: (72, 42, 75),
    10054: (68, 74, 85),
    10055: (70, 78, 69),
    10056: (68, 61, 71),
    10057: (72, 68, 77),
    10058: (54, 49, 80),
    10059: (72, 66, 75),
    10060: (92, 72, 73),
    10061: (74, 31, 47),
    10062: (68, 50, 49),
    10063: (71, 90, 81),
    10064: (72, 87, 85),
    10065: (65, 94, 77),
    10066: (65, 78, 71),
    10067: (42, 53, 65),
    10068: (66, 84, 69),
    10069: (70, 100, 104),
    10070: (97, 58, 66),
    10071: (71, 54, 61),
    10072: (73, 38, 55),
    10073: (70, 48, 63),
    10074: (72, 48, 64),
    10075: (63, 49, 68),
    10076: (63, 49, 68),
    10077: (63, 49, 68),
    10078: (63, 49, 68),
    10079: (63, 49, 68),
    10080: (74, 92, 90),
    10081: (59, 46, 76),
    10082: (69, 90, 64),
    10083: (68, 68, 72),
    10084: (71, 69, 75),
    10085: (73, 70, 67),
    10086: (67, 69, 75),
    10087: (71, 60, 86),
    10088: (66, 69, 110),
    10089: (70, 88, 117),
    10090: (72, 61, 111),
    10091: (78, 63, 105),
    10092: (68, 66, 109),
    10093: (80, 60, 100),
    10094: (69, 60, 112),
    10095: (69, 92, 98),
    10096: (72, 57, 77),
    10097: (80, 67, 116),
    10098: (56, 71, 105),
    10099: (69, 67, 75),
    10100: (72, 86, 100),
    10101: (72, 86, 100),
    10102: (72, 86, 100),
    10103: (72, 86, 100),
    10104: (72, 86, 100),
    10105: (72, 86, 100),
    10106: (63, 76, 120),
    10107: (70, 83, 75),
    10108: (72, 50, 102),
    10109: (72, 64, 80),
    10110: (72, 79, 84),
    100129: (64, 63, 71),
    100130: (71, 66, 74),
    100131: (65, 73, 77),
    100133: (56, 59, 81),
    100138: (82, 54, 81),
    100139: (85, 59, 81),
}


@lru_cache(maxsize=1)
def _circle():
    from PIL import Image, ImageDraw

    mask = Image.new("L", (512, 512))
    ImageDraw.Draw(mask).ellipse((0, 0, 511, 511), fill=255)
    return mask.resize((128, 128), Image.Resampling.LANCZOS)


def thumbnail(image, crop):
    from PIL import Image, ImageChops

    if image.width != image.height:
        raise ValueError("expected a square character texture")
    x, y, diameter = crop
    side = round(diameter * image.width / 144)
    left = round(x * image.width / 144 - side / 2)
    top = round(y * image.height / 144 - side / 2)
    # Outside the original canvas (e.g. small mascots at its foot) stays transparent.
    roi = image.convert("RGBA").crop((left, top, left + side, top + side))
    icon = roi.resize((128, 128), Image.Resampling.LANCZOS)
    icon.putalpha(ImageChops.multiply(icon.getchannel("A"), _circle()))
    if not icon.getbbox():
        raise ValueError("empty character thumbnail")
    return icon


def build(environment, texture):
    """Run only inside the bounded preview worker. Keep the main asset reference."""
    from UnityPy.enums import TextureFormat

    name = texture.m_Name
    model = int(name.removeprefix("No_"))
    bundle = environment.file
    if list(bundle.files) != ["CAB-" + name]:
        raise ValueError("unexpected character bundle")
    assets = [obj for obj in environment.objects if obj.type.name == "AssetBundle"]
    if len(assets) != 1 or len(environment.objects) != 2:
        raise ValueError("expected one portrait and its bundle")
    asset = assets[0].read()
    (path, info), = asset.m_Container
    if (path != f"assets/resources/ui/img_character/texture_char/{name.lower()}.png"
            or info.asset.m_PathID != texture.object_reader.path_id
            or asset.m_MainAsset.asset.m_PathID != info.asset.m_PathID):
        raise ValueError("unexpected portrait reference")
    avatar = "S_" + name
    texture.set_image(thumbnail(texture.image, CROPS[model]), target_format=TextureFormat.RGBA32)
    texture.m_Name = avatar
    texture.save()
    asset.m_Container = [(f"assets/resources/ui/img_character_s/texture_char_s/{avatar.lower()}.png", info)]
    asset.save()
    bundle.files["CAB-" + avatar] = bundle.files.pop("CAB-" + name)
    return bundle.save(packer="original")


def recorded_bundles(directory):
    """Only label files whose contents still match the generated bundle."""
    index = directory / ".generated-avatars.json"
    if not index.is_file() or index.resolve() != index:
        return {}
    try:
        if index.stat().st_size > 64 * 1024:
            raise ValueError("oversized avatar index")
        records = json.loads(index.read_bytes())
        if not isinstance(records, dict):
            raise ValueError("invalid avatar index")
    except (OSError, ValueError) as error:
        logging.warning("Cannot read generated avatar index: %s", error)
        return {}

    found = {}
    for model in CROPS:
        path = directory / f"S_No_{model}.assetbundle"
        if path.name not in records or not path.is_file() or path.resolve() != path:
            continue
        try:
            with path.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()
        except OSError as error:
            logging.warning("Cannot check S_No_%d: %s", model, error)
            continue
        if records[path.name] == digest:
            found[path.name] = digest
    return found


def _publish(path, data, *, replace=False):
    # Publish a complete file without overwriting an original supplied meanwhile.
    # On Windows rename rejects an existing destination. On POSIX only link does.
    with tempfile.TemporaryDirectory(dir=path.parent) as staging:
        temp = Path(staging) / path.name
        temp.write_bytes(data)
        if replace:
            temp.replace(path)
        elif os.name == "nt":
            temp.rename(path)
        else:
            path.hardlink_to(temp)


def install(directory, model, bundle, records):
    if directory.resolve() != directory:
        raise ValueError("unexpected avatar directory link")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"S_No_{model}.assetbundle"
    _publish(path, bundle)
    records[path.name] = hashlib.sha256(bundle).hexdigest()
    return path


def save_records(directory, records):
    data = json.dumps(records, indent=2, sort_keys=True) + "\n"
    _publish(directory / ".generated-avatars.json", data.encode("ascii"), replace=True)
