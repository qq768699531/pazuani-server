"""Validated management operations on the unified database."""

import hashlib
import json
from pathlib import Path

import character_definitions
import database
import database.core
from database import definitions as definition_database
import skill_definitions
from .inventory import _read_character


PAGE_SIZE = 50
_STATEMENTS = {}
_name = None
_lines = []
for _line in Path(__file__).with_name("admin_statements.sql").read_text(encoding="utf-8").splitlines():
    if _line.startswith("-- name: "):
        if _name is not None:
            _STATEMENTS[_name] = "\n".join(_lines).strip()
        _name, _lines = _line.removeprefix("-- name: ").strip(), []
        if not _name or _name in _STATEMENTS:
            raise ValueError("invalid admin statement")
    elif _name is None:
        if _line.strip():
            raise ValueError("admin statement file must start with a name")
    else:
        _lines.append(_line)
if _name is not None:
    _STATEMENTS[_name] = "\n".join(_lines).strip()
if not _STATEMENTS or any(not statement for statement in _STATEMENTS.values()):
    raise ValueError("empty admin statement")


def _revision(row, parameter, collection, grace_max=None):
    value = [row["name"], row["rarity"], parameter["param"]["em_attribute"],
             parameter["skill_ids"], parameter.get("special_override"),
             collection["collection_no"], collection.get("visible", True), grace_max]
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _grace_max(db, identifier):
    row = db.execute(_STATEMENTS["grace_capability"], (identifier,)).fetchone()
    return None if row is None else row[0]


def list_characters(path, search, page):
    if (not isinstance(search, str) or len(search) > 100
            or type(page) is not int or not 1 <= page <= 2 ** 31):
        raise ValueError("invalid search or page")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        total = db.execute(_STATEMENTS["count_characters"], (search, search, search)).fetchone()[0]
        rows = db.execute(_STATEMENTS["list_characters"],
                          (search, search, search, PAGE_SIZE, (page - 1) * PAGE_SIZE))
        characters = []
        for row in rows:
            param = {"em_attribute": row[4]}
            parameter = {"param": param, "skill_ids": dict(zip(
                ("em_spat", "em_cnat", "em_cnat2", "em_cnat3", "em_cnat4"), row[5:10]))}
            override = {key: value for key, value in zip(
                ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"), row[10:])
                if value is not None}
            if override:
                parameter["special_override"] = override
            character = {"id": row[0], "name": row[1], "rarity": row[2],
                         "star_level": row[3], "attribute": param["em_attribute"],
                         "collection_no": row[14], "collection_visible": bool(row[15])}
            character["revision"] = _revision(character, parameter, {
                "collection_no": row[14], "visible": bool(row[15])}, _grace_max(db, row[0]))
            characters.append(character)
        return {"total": total, "page": page, "page_size": PAGE_SIZE, "characters": characters}


def character_detail(path, character_id):
    if type(character_id) is not int or character_id < 0:
        raise ValueError("invalid character id")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        records, indexes = definition_database.read_connection(db)
        grace_max = _grace_max(db, character_id)
    catalog = character_definitions.parse(*records, indexes=indexes)
    if character_id not in catalog:
        raise LookupError("character not found")
    row = catalog[character_id]
    parameter = next(item for item in records[1] if item["id"] == character_id)
    character = next(item for item in records[0] if item["id"] == character_id)
    collection = next(item for item in records[5] if item["id"] == character_id)
    skills = skill_definitions.parse(records[2], records[3], indexes)
    choices = []
    for identifier, skill in skills.items():
        if skill["kind"] == "skill":
            raw = skill["param"]["em_cnattypeid"]
            choices.append({"id": identifier, "name": skill["param"]["em_cnatname"],
                            "type_index": None if raw in (0, 10000) else raw - 1,
                            "selectable": raw in (56, 57)})
    return {
        "id": character_id, "name": row["name"], "model_id": row["model_id"],
        "revision": _revision(character, parameter, collection, grace_max),
        "grace_max": grace_max,
        "rarity": row["rarity"], "star_level": row["star_level"],
        "collection_no": row["collection_no"], "collection_visible": row["collection_visible"],
        "stars": records[4],
        "attribute": row["param"]["em_attribute"], "skill_ids": parameter["skill_ids"],
        "skill_choices": choices, "skill_types": indexes["skill"],
        "special_types": indexes["special"], "special": row["param"]["em_spat"],
        "preview": {"portrait": None, "avatar": None, "special_icon": None},
    }


def update_characters(path, changes):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 100:
        raise ValueError("provide between 1 and 100 character changes")
    seen = set()
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            catalog = character_definitions.parse(*records, indexes=indexes)
            characters = {row["id"]: row for row in records[0]}
            parameters = {row["id"]: row for row in records[1]}
            collections = {row["id"]: row for row in records[5]}
            grace_values = {}
            skills = skill_definitions.parse(records[2], records[3], indexes)
            for change in changes:
                if (not isinstance(change, dict) or "id" not in change
                        or not set(change) <= {"id", "expected", "name", "rarity", "attribute",
                                               "skill_1", "skill_2", "skill_3", "skill_4", "special",
                                               "collection_no", "collection_visible", "grace_max"}
                        or not set(change) & {"name", "rarity", "attribute", "skill_1", "skill_2",
                                              "skill_3", "skill_4", "special", "collection_no", "collection_visible",
                                              "grace_max"}
                        or type(change["id"]) is not int
                        or change["id"] in seen):
                    raise ValueError("invalid or duplicate character change")
                identifier = change["id"]
                seen.add(identifier)
                if identifier not in catalog:
                    raise LookupError("character not found")
                row, parameter, collection = characters[identifier], parameters[identifier], collections[identifier]
                grace_values[identifier] = _grace_max(db, identifier)
                if "expected" in change and change["expected"] != _revision(
                        row, parameter, collection, grace_values[identifier]):
                    raise ValueError("character changed since it was loaded")
                if "grace_max" in change:
                    maximum = change["grace_max"]
                    if maximum is not None and (type(maximum) is not int or not 0 <= maximum < 2 ** 31):
                        raise ValueError("invalid grace capability")
                    for owner, serial in db.execute(_STATEMENTS["grace_capability_conflict"], (identifier,)):
                        instance = _read_character(db, owner, identifier, serial)
                        slots = instance.get("grace_num", 0)
                        if type(slots) is not int or slots < 0:
                            raise ValueError("invalid owned instance grace count")
                        if slots > (maximum or 0):
                            raise ValueError("grace capability is below an owned instance")
                    grace_values[identifier] = maximum
                if "collection_no" in change:
                    number = change["collection_no"]
                    if type(number) is not int or not 0 <= number < 2 ** 31:
                        raise ValueError("invalid collection number")
                    collection["collection_no"] = number
                if "collection_visible" in change:
                    visible = change["collection_visible"]
                    if type(visible) is not bool:
                        raise ValueError("invalid collection visibility")
                    collection["visible"] = visible
                if "name" in change:
                    name = change["name"]
                    if (not isinstance(name, str) or not name.strip() or len(name) > 100
                            or any(ord(char) < 32 or ord(char) == 127 for char in name)):
                        raise ValueError("invalid character name")
                    row["name"] = name
                    parameter["param"]["em_name"] = name
                if "attribute" in change:
                    attribute = change["attribute"]
                    if type(attribute) is not int or attribute not in range(5):
                        raise ValueError("invalid character attribute")
                    parameter["param"]["em_attribute"] = attribute
                if "rarity" in change:
                    rarity = change["rarity"]
                    if type(rarity) is not int or rarity not in {star["rarity_id"] for star in records[4]}:
                        raise ValueError("rarity is not defined")
                    row["rarity"] = rarity
                    parameter["param"]["rarity_id"] = rarity
                for key, field in (("skill_1", "em_cnat"), ("skill_2", "em_cnat2"),
                                   ("skill_3", "em_cnat3"), ("skill_4", "em_cnat4")):
                    if key not in change:
                        continue
                    skill_id = change[key]
                    skill = skills.get(skill_id) if type(skill_id) is int else None
                    if (skill is None or skill["kind"] != "skill"
                            or skill["param"]["em_cnattypeid"] not in (56, 57)):
                        raise ValueError("ordinary skill is not available")
                    parameter["skill_ids"][field] = skill_id
                if "special" in change:
                    special = change["special"]
                    fields = {"em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"}
                    if (not isinstance(special, dict) or not special or not set(special) <= fields
                            or any(type(value) is not int or not -(2 ** 31) <= value < 2 ** 31
                                   for value in special.values())
                            or ("em_geo" in special and special["em_geo"] - 1 not in indexes["special"])):
                        raise ValueError("invalid special fields")
                    override = parameter.setdefault("special_override", {})
                    override.update(special)
            catalog = character_definitions.parse(*records, indexes=indexes)
            for change in changes:
                if "collection_no" in change:
                    db.execute(_STATEMENTS["temporary_collection_number"], (-change["id"] - 1, change["id"]))
            for change in changes:
                identifier = change["id"]
                row, parameter, collection = characters[identifier], parameters[identifier], collections[identifier]
                if "grace_max" in change:
                    maximum = grace_values[identifier]
                    if maximum is None:
                        db.execute(_STATEMENTS["delete_grace_capability"], (identifier,))
                    else:
                        db.execute(_STATEMENTS["update_grace_capability"], (identifier, maximum))
                if "special" in change:
                    override = parameter["special_override"]
                    db.execute(_STATEMENTS["update_special_override"], (
                        identifier, *(override.get(key) for key in
                                      ("em_geo", "em_spattribute", "em_spaticonid", "em_spateffectid"))))
                db.execute(_STATEMENTS["update_character_name"], (
                    row["name"], row["rarity"], collection["collection_no"], int(collection["visible"]), identifier))
                db.execute(_STATEMENTS["update_character_parameters"],
                           (parameter["param"]["em_name"], parameter["param"]["em_attribute"],
                            parameter["param"]["rarity_id"],
                            parameter["skill_ids"]["em_cnat"], parameter["skill_ids"]["em_cnat2"],
                            parameter["skill_ids"]["em_cnat3"], parameter["skill_ids"]["em_cnat4"],
                            identifier))
            return catalog, {identifier: _revision(characters[identifier], parameters[identifier], collections[identifier],
                                                   grace_values[identifier])
                             for identifier in seen}


def list_players(path, search, page):
    if (not isinstance(search, str) or len(search) > 100
            or type(page) is not int or not 1 <= page <= 2 ** 31):
        raise ValueError("invalid search or page")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        total = db.execute(_STATEMENTS["count_players"], (search, search)).fetchone()[0]
        rows = db.execute(_STATEMENTS["list_players"], (search, search, PAGE_SIZE, (page - 1) * PAGE_SIZE))
        return {"total": total, "page": page, "page_size": PAGE_SIZE,
                "players": [{"user_id": row[0], "character_id": row[1]} for row in rows]}


def _user_id(user_id):
    if (not isinstance(user_id, str) or not user_id or len(user_id.encode("utf-8")) > 256
            or any(ord(char) < 32 or ord(char) == 127 for char in user_id)):
        raise ValueError("invalid player id")
    return user_id


def player_detail(path, user_id):
    from .admin_player import mail_record

    _user_id(user_id)
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_read"])
        player = db.execute(_STATEMENTS["player"], (user_id,)).fetchone()
        if player is None:
            raise LookupError("player not found")
        wallet = db.execute(_STATEMENTS["wallet"], (user_id,)).fetchone()
        items = db.execute(_STATEMENTS["player_items"], (user_id,)).fetchall()
        mails = db.execute(_STATEMENTS["player_mail"], (user_id,)).fetchall()
        draft = db.execute(_STATEMENTS["mail_draft"], (user_id,)).fetchone()
        return {
            "user_id": player[0], "character_id": player[1],
            "wallet": None if wallet is None else {"money": wallet[0], "anitama": wallet[1]},
            "items": [{"id": row[0], "name": row[1], "quantity": row[2]} for row in items],
            "mail": [{"uid": row[0], **mail_record(
                (row[1], row[7], row[2], row[8], row[3], row[4], row[5], row[6]))} for row in mails],
            "draft": None if draft is None else dict(zip(("subject", "body", "money", "anitama", "revision"), draft)),
        }


def update_player(path, user_id, changes):
    _user_id(user_id)
    if not isinstance(changes, dict) or not changes or not set(changes) <= {"wallet", "items"}:
        raise ValueError("invalid player changes")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            if db.execute(_STATEMENTS["player"], (user_id,)).fetchone() is None:
                raise LookupError("player not found")
            if "wallet" in changes:
                wallet = changes["wallet"]
                if (not isinstance(wallet, dict) or set(wallet) != {"money", "anitama", "expected"}
                        or any(type(wallet[key]) is not int or not 0 <= wallet[key] < 2 ** 31
                               for key in ("money", "anitama"))):
                    raise ValueError("invalid wallet")
                previous = db.execute(_STATEMENTS["wallet"], (user_id,)).fetchone()
                expected = wallet["expected"]
                if expected is not None and (not isinstance(expected, dict) or set(expected) != {"money", "anitama"}
                                              or any(type(value) is not int or not 0 <= value < 2 ** 31
                                                     for value in expected.values())):
                    raise ValueError("invalid expected wallet")
                if previous != (None if expected is None else (expected["money"], expected["anitama"])):
                    raise ValueError("wallet changed since it was loaded")
                db.execute(_STATEMENTS["update_wallet"], (user_id, wallet["money"], wallet["anitama"]))
            if "items" in changes:
                items = changes["items"]
                if not isinstance(items, list) or not 1 <= len(items) <= 100:
                    raise ValueError("invalid item changes")
                seen = set()
                for item in items:
                    if (not isinstance(item, dict) or set(item) != {"id", "quantity", "expected"}
                            or type(item["id"]) is not int or not -(2 ** 31) <= item["id"] < 2 ** 31
                            or type(item["quantity"]) is not int or not 0 <= item["quantity"] < 2 ** 31
                            or type(item["expected"]) is not int or not 0 <= item["expected"] < 2 ** 31
                            or item["id"] in seen):
                        raise ValueError("invalid item change")
                    seen.add(item["id"])
                    previous = db.execute(_STATEMENTS["player_item"], (user_id, item["id"])).fetchone()
                    if previous is None:
                        raise LookupError("player item not found")
                    if previous[0] != item["expected"]:
                        raise ValueError("player item changed since it was loaded")
                    if db.execute(_STATEMENTS["update_player_item"],
                                  (item["quantity"], user_id, item["id"])).rowcount != 1:
                        raise LookupError("player item not found")


def stars(path):
    with database.core.connect(path) as db:
        return [{"rarity_id": row[0], "star_level": row[1]}
                for row in db.execute(_STATEMENTS["list_stars"])]


def update_star(path, rarity_id, star_level, expected):
    if (type(rarity_id) is not int or not 0 <= rarity_id < 2 ** 31
            or type(star_level) is not int or not 1 <= star_level < 2 ** 31
            or (expected is not None and (type(expected) is not int or not 1 <= expected < 2 ** 31))):
        raise ValueError("invalid rarity or star level")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            previous = db.execute(_STATEMENTS["select_star"], (rarity_id,)).fetchone()
            if (None if previous is None else previous[0]) != expected:
                raise ValueError("star definition changed since it was loaded")
            records, indexes = definition_database.read_connection(db)
            for star in records[4]:
                if star["rarity_id"] == rarity_id:
                    star["star_level"] = star_level
                    break
            else:
                records[4].append({"rarity_id": rarity_id, "star_level": star_level})
            catalog = character_definitions.parse(*records, indexes=indexes)
            db.execute(_STATEMENTS["update_star"], (rarity_id, star_level))
            return catalog


def skill_library(path):
    skills, effects, indexes = definition_database.read_skill_library(path)
    parsed = skill_definitions.parse(skills, effects, indexes)
    return {"records": [{"id": row["id"], "kind": row["kind"], "name": row["name"],
                         "description": row["description"],
                         "param": parsed[row["id"]]["param"]} for row in skills],
            "indexes": indexes}


def update_skill_text(path, identifier, kind, name, description, expected):
    if (type(identifier) is not int or not 0 <= identifier < 2 ** 31
            or kind not in ("skill", "special") or not isinstance(name, str)
            or not name.strip() or len(name) > 100 or not isinstance(description, str)
            or not description.strip() or len(description) > 1000 or not isinstance(expected, dict)
            or set(expected) != {"name", "description"}
            or any(ord(char) < 32 and char not in "\n\t" for char in name + description)):
        raise ValueError("invalid skill text")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            records, indexes = definition_database.read_connection(db)
            row = next((entry for entry in records[2]
                        if entry["id"] == identifier and entry["kind"] == kind), None)
            if row is None:
                raise LookupError("skill record not found")
            if any(row[key] != expected[key] for key in ("name", "description")):
                raise ValueError("skill record changed since it was loaded")
            row["name"], row["description"] = name, description
            catalog = character_definitions.parse(*records, indexes=indexes)
            db.execute(_STATEMENTS["update_skill_text" if kind == "skill" else "update_special_text"],
                       (name, description, identifier))
            return catalog


def mail_draft(path, user_id):
    _user_id(user_id)
    with database.core.connect(path) as db:
        if db.execute(_STATEMENTS["player"], (user_id,)).fetchone() is None:
            raise LookupError("player not found")
        row = db.execute(_STATEMENTS["mail_draft"], (user_id,)).fetchone()
        return None if row is None else dict(zip(("subject", "body", "money", "anitama", "revision"), row))


def update_mail_draft(path, user_id, draft, expected):
    _user_id(user_id)
    if (not isinstance(draft, dict) or set(draft) != {"subject", "body", "money", "anitama"}
            or not isinstance(draft["subject"], str) or len(draft["subject"]) > 100
            or not isinstance(draft["body"], str) or len(draft["body"]) > 4000
            or any(type(draft[key]) is not int or not 0 <= draft[key] < 2 ** 31 for key in ("money", "anitama"))
            or (expected is not None and (type(expected) is not int or not 1 <= expected < 2 ** 31))):
        raise ValueError("invalid mail draft")
    with database.core.connect(path) as db:
        db.execute(_STATEMENTS["begin_write"])
        with db:
            if db.execute(_STATEMENTS["player"], (user_id,)).fetchone() is None:
                raise LookupError("player not found")
            current = db.execute(_STATEMENTS["mail_draft"], (user_id,)).fetchone()
            if (None if current is None else current[4]) != expected:
                raise ValueError("mail draft changed since it was loaded")
            revision = 1 if current is None else current[4] + 1
            if revision >= 2 ** 31:
                raise ValueError("mail draft revision limit exceeded")
            db.execute(_STATEMENTS["update_mail_draft"], (user_id, draft["subject"], draft["body"],
                                                        draft["money"], draft["anitama"], revision))
            return revision
