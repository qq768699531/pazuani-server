"""角色详情读取；资料由集成方提供，不合成原版技能或描述。"""

import copy

from game import character_collection
from game.domain.numeric_rules import is_client_int
from game.skill_definitions import SKILLS, validate_skill


STATUS_FIELDS = frozenset(("em_spat", *SKILLS, "has_description"))


def status(value):
    if (not isinstance(value, dict) or set(value) != STATUS_FIELDS
            or type(value["has_description"]) is not bool):
        raise ValueError("invalid character status")
    validate_skill(value["em_spat"], "special")
    for key in SKILLS:
        validate_skill(value[key], "skill")
    # v63000 MyPageCharaFormation 0x554264 请求候选武将，0x554990–0x554994
    # 将整个 em_spat 写入编队。无必杀或无常时技时保留原有空文本。
    special, skill = value["em_spat"], value["em_cnat"]
    empty_skill = skill["em_cnattypeid"] in (0, 10000) and not skill["em_cnatinst"]
    if (not special["em_spatname"].strip()
            or (special["em_geo"] != 0 and not special["em_spatinst"].strip())
            or (not empty_skill and not skill["em_cnatname"].strip())):
        raise ValueError("incomplete character status")
    return copy.deepcopy(value)


def description(value):
    if (not isinstance(value, dict) or set(value) != {"name", "description"}
            or any(not isinstance(value[key], str) or not value[key].strip()
                   for key in ("name", "description"))):
        raise ValueError("invalid character description")
    return copy.deepcopy(value)


def public_detail(key, catalog, *, want_status):
    """INetReqCharaStatus and INetReqCharaDescription both select by em_id."""
    if not is_client_int(key):
        raise ValueError("invalid character identifier")
    row = (catalog or {}).get(key)
    if not character_collection.is_public(key, row):
        raise LookupError("character detail unavailable")
    param = row.get("param")
    if not isinstance(param, dict) or param.get("em_id") != key:
        raise LookupError("character identity unavailable")
    available = character_collection.has_description(row)
    if not want_status:
        if not available:
            raise LookupError("character description unavailable")
        return description(dict(name=param["em_name"], description=row["description"]))

    fields = {field: param.get(field) for field in STATUS_FIELDS}
    fields["has_description"] = available
    try:
        result = status(fields)
    except ValueError as error:
        raise LookupError("incomplete character status") from error
    special = result["em_spat"]
    if (special["em_geo"] == 100 or special["em_spatname"] == "Default special"
            or any(result[field]["em_cnatname"] == "Default skill"
                   for field in SKILLS)):
        raise LookupError("unverified character skills")
    return result
