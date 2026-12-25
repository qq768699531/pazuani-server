"""Editable atlas of ordinary Event scripts from the registered game resources."""
from functools import lru_cache
from pathlib import Path
from database import story_store
import json
import logging
import xml.etree.ElementTree as ET

from game.resource_catalog import ROOT_PATH
from game import story_progress
from . import preview, story_timeline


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
            if kind in ("4", "10", "15", "17"):
                keys[kind] = {int(k.get("Frame")): k.findtext("Value") for k in track.findall("Key")}
        for frame, number in keys.get("4", {}).items():
            if not 0 <= frame < frames:
                continue
            index = int(number)
            if not 0 <= index < len(lines):
                raise ValueError("invalid dialogue index")
            dialogue.append(dict(frame=frame, line=index + 1, speaker=int(keys["10"][frame]),
                                 style=int(keys["15"][frame]) if frame in keys.get("15", {}) else None,
                                 label=keys.get("17", {}).get(frame), text=lines[index].replace("\\n", "\n")))
    return dict(group=message.parent.name, frames=frames, actors=list(dict.fromkeys(actors)),
                dialogue=sorted(dialogue, key=lambda row: row["frame"]))


@lru_cache(maxsize=96)
def _script(event, xml, txt, header):
    return _read_script(event, _text(xml, header), _text(txt, header))


@lru_cache(maxsize=96)
def _read_script(event, xml, txt):
    return dict(parse(xml, txt, event), layers=story_timeline.read_layers(ET.fromstring(xml)))


def view(server):
    snapshot = story_progress.catalog(server.db)
    changes, actors, parts = snapshot.edits, snapshot.actors, snapshot.parts
    catalog = server.resource_catalog
    by_event = {}
    for part, row in parts.items():
        for field in story_progress.EVENTS:
            if row[field]:
                by_event.setdefault(row[field], []).append(dict(
                    part=part, slot=field, stage=row["stage_info"]["stage_name"],
                    requires=row["requires"]))
    items = []
    for event in story_progress.STORY_IDS:
        item = dict(id=event, stages=by_event.get(event, []))
        saved = changes.get("scripts", {}).get(str(event))
        if saved:
            item.update(_read_script(event, **saved))
        elif catalog.configured:
            try:
                item.update(_script(event, _source(catalog, event, "xml"),
                                    _source(catalog, event, "txt"), server.preview_metadata))
            except Exception as exc:
                # An unreadable Unity bundle must not hide the remaining scripts.
                logging.warning("Story atlas Event %s unavailable (%s)", event, type(exc).__name__)
        if "dialogue" not in item:
            item.update(error="剧情资源缺失或无法解析", actors=[], dialogue=[])
        items.append(item)
    return dict(revision=changes["revision"], items=items, actors={key: {k: row[k] for k in ("name", "model_id", "star_id")}
                                     for key, row in actors.items() if key > 0})


def _string(value, limit):
    if (not isinstance(value, str) or not value.strip() or len(value) > limit or "\0" in value
            or len(value.encode("utf-8")) > limit * 4):
        raise ValueError("文字为空或超出长度限制")
    return value


def _validate_graph(rows):
    pending, done = set(), set()

    def visit(part):
        if part in pending:
            raise ValueError("前置条件存在循环依赖")
        if part in done or part not in rows:
            return
        pending.add(part)
        for parent, _ in rows[part]["requires"]:
            visit(parent)
        pending.remove(part)
        done.add(part)

    for part in rows:
        visit(part)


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


def event_bundle(server, event, kind, changes=None):
    if changes is None:
        changes = story_store.edits(getattr(server, "db", None))
    script = changes.get("scripts", {}).get(str(event))
    if script:
        return _rewrite(_source(server.resource_catalog, event, kind), server.preview_metadata, script[kind])


def _event(row):
    events = [row[field] for field in story_progress.EVENTS if row[field]]
    if len(events) != 1 or events[0] not in story_progress.STORY_IDS:
        raise ValueError("篇章未对应单个普通剧情事件")
    return events[0]


def form(server, part, snapshot=None):
    snapshot = snapshot or story_progress.catalog(server.db)
    if type(part) is not int or part not in snapshot.parts:
        raise ValueError("剧情篇章不存在")
    row = snapshot.parts[part]
    event = _event(row)
    saved = snapshot.edits.get("scripts", {}).get(str(event))
    catalog = server.resource_catalog
    script = (_read_script(event, **saved) if saved else
              _script(event, _source(catalog, event, "xml"), _source(catalog, event, "txt"), server.preview_metadata))
    actors = []
    for key in script["actors"]:
        role = snapshot.actors.get(key)
        if not role:
            raise ValueError("出场角色不存在")
        actors.append(dict(role_id=key, name=role["name"], model_id=role["model_id"], star_id=role["star_id"]))
    return dict(form_revision=str(snapshot.edits["revision"]), payload=row["stage_info"]["stage_name"],
                event=str(event), requires=json.dumps(row["requires"]), actors=actors, frames=str(script["frames"]),
                layers=json.dumps(script["layers"], ensure_ascii=False, indent=2),
                lines=[{k: line[k] for k in ("frame", "speaker", "label", "style", "text")}
                       for line in script["dialogue"]])


def save_form(server, part, expected, changes):
    if (not isinstance(changes, dict) or not changes
            or not set(changes) <= {"payload", "actors", "frames", "layers", "lines"}):
        raise ValueError("只能修改篇章名称、角色模型与星级、帧数、对白和时间轴")
    snapshot = story_progress.catalog(server.db)
    original = form(server, part, snapshot)
    if expected != original["form_revision"]:
        raise ValueError("剧情已被其他操作更新，请重新打开页面后编辑")
    stages, actors, dialogue = [], {}, {}
    if "payload" in changes:
        stages.append(dict(part=part, name=changes["payload"], requires=snapshot.parts[part]["requires"]))
    if "actors" in changes:
        rows = changes["actors"]
        if not isinstance(rows, list) or len(rows) != len(original["actors"]):
            raise ValueError("不能增删出场角色")
        for old, new in zip(original["actors"], rows):
            if (not isinstance(new, dict) or set(new) != set(old) or new["name"] != old["name"]
                    or new["role_id"] != old["role_id"] or any(type(new[k]) is not int
                    for k in ("role_id", "model_id", "star_id"))):
                raise ValueError("剧情角色仅可修改模型和星级")
            if new != old:
                actors[str(old["role_id"])] = dict(model_id=new["model_id"], star_id=new["star_id"])
    if changes.keys() & {"frames", "layers", "lines"}:
        data = original | changes
        frames, layers, lines = data["frames"], data["layers"], data["lines"]
        if (not isinstance(frames, str) or not frames.isascii() or not frames.isdecimal()
                or not isinstance(layers, str) or not isinstance(lines, list)):
            raise ValueError("剧情帧数、时间轴或对白格式无效")
        try:
            layers = json.loads(layers)
        except (ValueError, RecursionError):
            raise ValueError("时间轴必须为有效 JSON") from None
        if any(not isinstance(line, dict) for line in lines):
            raise ValueError("对白格式无效")
        dialogue = dict(frames=int(frames), layers=layers,
                        lines=[dict({"label": None, "style": None}, **line) for line in lines])
    return save(server, int(original["event"]), int(expected), stages, actors, dialogue, form_part=part)


def save(server, event, expected, stages, actors, dialogue, *, form_part=None):
    db = server.db
    snapshot = story_progress.catalog(db)
    changes = snapshot.edits
    if type(expected) is not int or expected != changes["revision"]:
        raise ValueError("剧情已被其他操作更新，请重新打开页面后编辑")
    if type(event) is not int or event not in story_progress.STORY_IDS:
        raise ValueError("无效的剧情 ID")
    rows = snapshot.parts
    valid = {part for part, row in rows.items() if any(row[field] == event for field in story_progress.EVENTS)}
    if not isinstance(stages, list) or not isinstance(actors, dict) or not isinstance(dialogue, dict):
        raise ValueError("无效的剧情内容")
    for stage in stages:
        if not isinstance(stage, dict) or set(stage) != {"part", "name", "requires"}:
            raise ValueError("无效的剧情关卡")
        part, requires = stage["part"], stage["requires"]
        if type(part) is not int or part not in valid or not story_progress._conditions(requires):
            raise ValueError("无效的剧情或前置条件")
        valid.remove(part)
        if requires != rows[part]["requires"]:
            raise ValueError("后台不能增删剧情前置条件")
        changes["parts"][str(part)] = dict(name=_string(stage["name"], 100).strip(), requires=requires)
    updated, _ = story_progress.apply_edits(rows, {}, changes)
    _validate_graph(updated)
    if any(not isinstance(actor, dict) or set(actor) != {"model_id", "star_id"} for actor in actors.values()):
        raise ValueError("剧情角色仅可修改模型和星级")
    if actors or dialogue:
        saved = changes.get("scripts", {}).get(str(event))
        original = (_read_script(event, **saved) if saved else
                    _script(event, _source(server.resource_catalog, event, "xml"),
                            _source(server.resource_catalog, event, "txt"), server.preview_metadata))
        for key, actor in actors.items():
            if key not in {str(k) for k in original["actors"]}:
                raise ValueError("无效的出场角色")
            model = actor["model_id"]
            if (type(model) is not int or type(actor["star_id"]) is not int or actor["star_id"] not in range(8)
                    or f"{ROOT_PATH}/Android/UI/img_character/texture_char/No_{model}.assetbundle"
                    not in server.resource_catalog.files):
                raise ValueError("立绘资源或星级无效")
            changes["actors"][key] = actor
        if dialogue:
            xml = saved["xml"] if saved else _text(
                _source(server.resource_catalog, event, "xml"), server.preview_metadata)
            script = story_timeline.compile_script(xml, dialogue)
            parsed = _read_script(event, **script)
            roles = snapshot.actors
            # Events such as 104 use NAME=1 with NAME_STRING and no CHARA definition.
            inline = {line["speaker"] for line in original["dialogue"] if line["label"]}
            if (any(role <= 0 or role not in roles for role in parsed["actors"])
                    or any(line["speaker"] != -1 and line["speaker"] not in roles
                           and not (line["speaker"] in inline and line["label"])
                           for line in parsed["dialogue"])):
                raise ValueError("剧情角色或说话人编号无效")
            changes.setdefault("scripts", {})[str(event)] = script
            for kind in ("xml", "txt"):
                event_bundle(server, event, kind, changes)
    story_store.save(db, changes, expected)
    return view(server) if form_part is None else form(server, form_part)
