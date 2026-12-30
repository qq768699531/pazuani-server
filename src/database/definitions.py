"""Semantic access to character, skill and star definitions."""

import json
import math

from sqlalchemy import select

from . import core
from . import definition_fields as fields
from . import tables as t


_RULE_TABLES = {model.__tablename__: model for model in (
    t.CommanderProgressionRules, t.CharacterProgressionRules, t.CharacterSynthesisRules,
    t.CharacterInitialValues, t.RecoveryRules, t.EconomyRules, t.HomeMenuRules,
)}
_LIBRARIES = {"skill": (t.Skills, t.SkillEffects, t.SkillTypes),
              "special": (t.Specials, t.SpecialEffects, t.SpecialTypes)}


def _indexes(db):
    return {kind: [row.type_index for row in db.find(types, order_by=(types.type_index,))]
            for kind, (_, _, types) in _LIBRARIES.items()}


def _read_libraries(db):
    skills, effects = [], []
    for kind, (skill, effect, _) in _LIBRARIES.items():
        skills.extend(dict(row.record(), kind=kind) for row in db.find(skill, order_by=(skill.id,)))
        for row in db.find(effect, order_by=(effect.id,)):
            param = row.record()
            effects.append({"id": param.pop("id"), "kind": kind, "param": param})
    return skills, effects, _indexes(db)


def read_client_symbols(path):
    with core.connect(path) as db:
        return db.fetch(t.ClientSymbols, order_by=(t.ClientSymbols.enum_name, t.ClientSymbols.value)).fetchall()


def read_skill_library(path):
    with core.connect(path) as db:
        return _read_libraries(db)


def awakening_rules(db):
    rules = {}
    for kind, key, slot, name, level in db.fetch(t.AwakeningRules):
        rules.setdefault((kind, key), {})[slot] = (name, level)
    return rules


def read_connection(db, *, character_id=None):
    """Read one admin detail or the full catalog with libraries in the same snapshot."""
    c, m, p, k = t.Characters, t.CharacterModels, t.CharacterParameters, t.CharacterSkills
    identity = select(c, m.model_id, m.awake_model_id, m.costume_model_id).outerjoin(m, c.id == m.id)
    stats = (select(p, c.id.label("em_id"), c.name.label("em_name"), m.model_id,
                    c.star_id.label("rarity_id"), c.collection_no.label("book_no"), m.awake_model_id,
                    k.special_id, k.skill_1, k.skill_2, k.skill_3, k.skill_4)
             .select_from(p).outerjoin(c, c.id == p.id).outerjoin(m, m.id == p.id).outerjoin(k, k.id == p.id))
    filters = {}
    if character_id is not None:
        identity = identity.where(c.id == character_id)
        stats = stats.where(p.id == character_id)
        filters["id"] = character_id
    characters, collections = [], []
    for row in db.mappings(identity.order_by(c.id)):
        collections.append({"id": row["id"], "collection_no": row.pop("collection_no")})
        characters.append(row)
    if character_id is not None and not characters:
        raise LookupError("character not found")
    parameters = []
    for row in db.mappings(stats.order_by(p.id)):
        param = {key: row[key] for key in fields.CHARACTER}
        # StockChara stores the selected outfit per card. Only the wire format uses -1.
        param["costume_change_id"] = 0
        if type(param["has_description"]) is not int or param["has_description"] not in (0, 1):
            raise ValueError("invalid character description flag")
        param["has_description"] = bool(param["has_description"])
        awake = {key: row["awake_" + key] for key in fields.AWAKE_VALUES}
        awake["awake_model_id"] = row["awake_model_id"]
        if type(awake["lv_max"]) is not int or awake["lv_max"] not in (0, 1):
            raise ValueError("invalid awake maximum flag")
        awake["lv_max"] = bool(awake["lv_max"])
        parameters.append({"id": row["id"], "param": param, "awake_param": awake,
                           "skill_ids": dict(em_spat=row["special_id"], em_cnat=row["skill_1"],
                                             em_cnat2=row["skill_2"], em_cnat3=row["skill_3"],
                                             em_cnat4=row["skill_4"])})
    by_id = {row["id"]: row for row in parameters}
    for row in db.find(t.CharacterSpecialOverrides, **filters):
        if row.id not in by_id:
            raise ValueError(f"unknown special override character_id={row.id}")
        overrides = dict(em_geo=row.geo, em_spattribute=row.attribute, em_spaticonid=row.icon_id,
                         em_spateffectid=row.effect_id)
        by_id[row.id]["special_override"] = {key: value for key, value in overrides.items() if value is not None}
    skills, effects, indexes = _read_libraries(db)
    return (characters, parameters, skills, effects, stars(db), collections, awakening_rules(db)), indexes


def stars(db):
    return [row.record() for row in db.find(t.Stars, order_by=(t.Stars.star_id,))]


def model_rules(db):
    db = db.reader()
    levels = dict(db.fetch(t.CharacterAppearances))
    profiles = {row.model_id: row.record() for row in db.find(t.BattleProfiles)}
    return levels, profiles


def read_catalog(path):
    with core.connect(path) as db:
        records, indexes = read_connection(db)
        return records, indexes, model_rules(db)


def evolution_routes(db):
    db = core.session(db)
    if not hasattr(db, "execute"):
        with core.connect(db) as conn:
            return evolution_routes(conn)
    return [(row[:4], row[4:]) for row in db.reader().fetch(t.EvolutionRoutes)]


def evolution_recipes(db):
    db = core.session(db)
    db = db.reader()
    recipes = {}
    r = t.EvolutionRecipes
    for book, model, slot, material, name in db.fetch(r, order_by=(r.book_no, r.model_id, r.slot_no)):
        items = recipes.setdefault((book, model), [])
        if slot != len(items) + 1:
            raise ValueError("missing evolution material slot")
        items.append((material, name))
    return recipes


def has_model(path, model_id):
    with core.connect(path) as db:
        return db.get(t.CharacterModels, model_id=model_id) is not None


def read_story_characters(path):
    with core.connect(path) as db:
        return [row.record() for row in db.find(t.StoryCharacters, order_by=(t.StoryCharacters.id,))]


def read_tutorials(path):
    with core.connect(path) as db:
        rows = [{"selection": selection, "character_id": character_id, "stories": []}
                for selection, character_id in db.fetch(t.TutorialSelections, order_by=(t.TutorialSelections.selection,))]
        by_selection = {row["selection"]: row for row in rows}
        stories = t.TutorialStories
        order = (stories.selection, stories.adv_part_id, stories.area_id)
        for selection, adv, area, top, start, end, home in db.fetch(stories, order_by=order):
            if selection not in by_selection:
                raise ValueError("orphan tutorial story")
            by_selection[selection]["stories"].append({
                "adv_part_id": adv, "area_id": area,
                "response": {"top_event_id": top, "start_event_id": start, "end_event_id": end,
                             "home_event_id": home, "area_id": area, "advPartId": adv}})
        return rows


def read_story_gifts(path):
    gift = t.StoryGiftDefinitions
    with core.connect(path) as db:
        return [row.record() for row in db.find(gift, order_by=(gift.adv_part_id, gift.event_type, gift.id))]


def _decode_rule_rows(rows):
    entries = {}
    for path, kind, value in rows:
        if not isinstance(path, str) or (path and not path.startswith("/")):
            raise ValueError("invalid rule path")
        segments = []
        for segment in path.split("/")[1:]:
            decoded = segment.replace("~1", "/").replace("~0", "~")
            if decoded.replace("~", "~0").replace("/", "~1") != segment:
                raise ValueError("invalid rule path")
            segments.append(decoded)
        key = tuple(segments)
        if key in entries:
            raise ValueError("duplicate rule path")
        entries[key] = (kind, value)
    if () not in entries:
        raise ValueError("missing rule root")
    children = {}
    for key in entries:
        if key:
            if key[:-1] not in entries:
                raise ValueError("orphan rule path")
            children.setdefault(key[:-1], []).append(key[-1])

    def build(key):
        kind, value = entries[key]
        names = children.get(key, [])
        if kind == "object" and value is None:
            return {name: build(key + (name,)) for name in names}
        if kind == "array" and value is None:
            if sorted(names, key=lambda x: (len(x), x)) != [str(i) for i in range(len(names))]:
                raise ValueError("invalid rule array")
            return [build(key + (str(i),)) for i in range(len(names))]
        if names:
            raise ValueError("scalar rule has children")
        if kind == "boolean" and type(value) is int and value in (0, 1):
            return bool(value)
        if kind == "integer" and type(value) is int:
            return value
        if kind == "real" and type(value) is float and math.isfinite(value):
            return value
        if kind == "text" and isinstance(value, str):
            return value
        if kind == "null" and value is None:
            return None
        raise ValueError("invalid rule value")

    return build(())


def read_rules(path, domain):
    path = core.session(path)
    if domain not in _RULE_TABLES:
        raise ValueError("unknown rule domain")
    if not hasattr(path, "execute"):
        with core.connect(path) as db:
            return read_rules(db, domain)
    rows = path.find(_RULE_TABLES[domain])
    return _decode_rule_rows((row.path, row.kind, json.loads(row.value)) for row in rows)


def shared(db):
    """发放和编辑共用定义，在事务结束前保持读取到的配置不变。"""
    return core.session(db).reader(shared=True)


def read_for_statistics(db, identifier):
    # 先锁住修改的行，再用同一个快照重建目录。
    if not db.exists(t.CharacterParameters, id=identifier):
        raise LookupError("character not found")
    return read_connection(db.reader())


def update_statistics(db, identifier, values):
    db.change(t.CharacterParameters, values, id=identifier)


def save_initial(db, identifier, character, parameter):
    db.change(t.CharacterModels, {key: character[key] for key in
                                  ("model_id", "awake_model_id", "costume_model_id")}, id=identifier)
    awake = parameter["awake_param"]
    db.change(t.CharacterParameters, dict(awake_hp_up=awake["hp_up"], awake_atk_up=awake["atk_up"],
                                          awake_rec_up=awake["rec_up"], awake_lv=awake["lv"],
                                          awake_cost=awake["cost"], awake_lv_max=int(awake["lv_max"])),
              id=identifier)


def reserve_collection_numbers(db, identifiers):
    # 同一批可以互换图鉴号，写入最终编号前先释放唯一键。
    rows = [(-key - 1, key) for key in identifiers]
    if rows:
        db.change_many(t.Characters, (t.Characters.collection_no,), rows)


def save_character(db, identifier, row, parameter, collection):
    db.change(t.Characters, dict(name=row["name"], star_id=row["star_id"],
                                 collection_no=collection["collection_no"]), id=identifier)
    param = parameter["param"]
    db.change(t.CharacterParameters, dict(em_attribute=param["em_attribute"], em_grace_max=param["em_grace_max"]),
              id=identifier)
    skills = parameter["skill_ids"]
    db.change(t.CharacterSkills, dict(skill_1=skills["em_cnat"], skill_2=skills["em_cnat2"],
                                      skill_3=skills["em_cnat3"], skill_4=skills["em_cnat4"]), id=identifier)


def save_grace_capacity(db, identifier, maximum):
    if maximum is None:
        db.remove(t.CharacterGraceCapabilities, char_id=identifier)
    else:
        db.sync(t.CharacterGraceCapabilities(identifier, maximum))


def save_special_override(db, identifier, override):
    db.sync(t.CharacterSpecialOverrides(identifier, override.get("em_geo"), override.get("em_spattribute"),
                                        override.get("em_spaticonid"), override.get("em_spateffectid")))


def star(db, star_id):
    return db.get(t.Stars, star_id=star_id)


def skill_type_labels(db):
    return db.find(t.SkillTypeLabels)


def skill_type_exists(db, identifier):
    return db.exists(t.SkillTypes, type_index=identifier)


def save_skill_type_label(db, identifier, name, description):
    db.sync(t.SkillTypeLabels(identifier, name, description))


def update_effect(db, kind, identifier, values):
    db.change(_LIBRARIES[kind][1], values, id=identifier)


def update_skill_text(db, kind, identifier, name, description):
    db.change(_LIBRARIES[kind][0], dict(name=name, description=description), id=identifier)
