"""Read-only atlas of ordinary Event scripts from the registered game resources."""
from functools import lru_cache
from pathlib import Path
import logging
import xml.etree.ElementTree as ET

from resource_catalog import ROOT_PATH
import story_progress
from . import preview


def _source(catalog, event, kind):
    name = f"{kind}_Event_{event:06d}"
    path = catalog.files.get(f"{ROOT_PATH}/Android/Event/{kind}/{name}.assetbundle")
    if not path:
        raise LookupError("missing bundle")
    path = path.resolve(strict=True)
    if not path.is_relative_to(catalog.source_root):
        raise LookupError("invalid bundle path")
    stat = path.stat()
    return path, stat.st_size, stat.st_mtime_ns


def _text(source, header):
    path, size, _ = source
    if preview.UnityPy is None:
        raise LookupError("missing UnityPy")
    data, _ = preview._read_bundle(path, size, header)
    bundle = preview.UnityPy.load(data)
    asset, = [obj.read() for obj in bundle.objects if obj.type.name == "TextAsset"]
    if asset.m_Name != path.stem.split("_", 1)[1]:
        raise ValueError("unexpected text asset")
    return asset.m_Script.lstrip("\ufeff")


def parse(xml, text, event):
    root = ET.fromstring(xml)
    frames = int(root.findtext("TotalFrame"))
    message = Path(root.findtext("MessageFile"))
    if message.name != f"Event_{event:06d}.txt":
        raise ValueError("mismatched message file")
    lines = text.splitlines()
    actors, dialogue = [], []
    for element in root.findall("Element"):
        if element.get("Type") == "0":
            actors.append(int(element.findtext("ID")))
        keys = {}
        for track in element.findall(".//KeyFrame"):
            kind = track.get("Type")
            if kind in ("4", "10", "17"):
                keys[kind] = {int(k.get("Frame")): k.findtext("Value") for k in track.findall("Key")}
        for frame, number in keys.get("4", {}).items():
            if not 0 <= frame < frames:
                continue
            index = int(number)
            if not 0 <= index < len(lines):
                raise ValueError("invalid dialogue index")
            dialogue.append(dict(frame=frame, line=index + 1, speaker=int(keys["10"][frame]),
                                 label=keys.get("17", {}).get(frame), text=lines[index].replace("\\n", "\n")))
    return dict(group=message.parent.name, frames=frames, actors=list(dict.fromkeys(actors)),
                dialogue=sorted(dialogue, key=lambda row: row["frame"]))


@lru_cache(maxsize=96)
def _script(event, xml, txt, header):
    return parse(_text(xml, header), _text(txt, header), event)


def view(server):
    catalog = server.resource_catalog
    actors = story_progress.characters(server.db)
    parts = story_progress.parts(server.db, None)
    by_event = {}
    for part, row in parts.items():
        for field in story_progress.EVENTS:
            if row[field]:
                by_event.setdefault(row[field], []).append(dict(
                    part=part, slot=field, stage=row["stage_info"]["stage_name"],
                    requires=row["requires"][-1:] if parts is story_progress.SEQUENCE else row["requires"]))
    items = []
    for event in story_progress.STORY_IDS:
        item = dict(id=event, stages=by_event.get(event, []))
        if catalog.configured:
            try:
                item.update(_script(event, _source(catalog, event, "xml"),
                                    _source(catalog, event, "txt"), server.preview_metadata))
            except Exception as exc:
                # An unreadable Unity bundle must not hide the remaining scripts.
                logging.warning("Story atlas Event %s unavailable (%s)", event, type(exc).__name__)
        if "dialogue" not in item:
            item.update(error="剧情资源缺失或无法解析", actors=[], dialogue=[])
        items.append(item)
    return dict(items=items, actors={key: {k: row[k] for k in ("name", "model_id", "star_id")}
                                     for key, row in actors.items() if key > 0})
