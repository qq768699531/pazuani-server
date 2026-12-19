"""Local synthesis rules and atomic changes, not original server values."""

import copy
import struct
import server_clock
import character_inventory
import puzzle_rules
import database
import database.character
from database import definitions as definition_database
import numeric_rules


MAX_INT = 2 ** 31 - 1


def campaign(tx, user):
    # The last two days of each local event cycle, after three training clears.
    now = server_clock.unix_seconds()
    left = server_clock.week_end(now) - now
    active = left <= 172800 and tx.training_state(user)[1] >= 3
    return dict(enableFlag=active, rate=1.5 if active else 1.0, last_second=left if active else 0)


def load_rules(path=None):
    rules = definition_database.read_rules(path or definition_database.DEFAULT_PATH,
                                           "character_synthesis_rules")
    integer_fields = ("material_base_experience", "material_experience_rate",
                      "powerup_money_per_material", "powerup_level_cost_rate",
                      "awakening_max_level", "awakening_attribute_per_level")
    if (not isinstance(rules, dict) or set(rules) != set(integer_fields) | {"awakening_materials"}
            or any(type(rules[k]) is not int or not 0 <= rules[k] <= MAX_INT for k in integer_fields)
            or not 1 <= rules["awakening_max_level"] <= 99):
        raise ValueError("invalid synthesis rules")
    materials = rules["awakening_materials"]
    # This list is also returned as the original client `awakeRaccoonDog`
    # payload, so each item keeps the protocol key `rarity` for its star limit.
    if (not isinstance(materials, list)
            or any(not isinstance(item, dict) or set(item) != {"chara_id", "rarity"}
                   or any(type(item[key]) is not int or not 0 <= item[key] <= MAX_INT
                          for key in ("chara_id", "rarity")) for item in materials)
            or len({item["chara_id"] for item in materials}) != len(materials)):
        raise ValueError("invalid awakening materials")
    return rules


def _awake_material_allowed(target, material, rules):
    target_id = target["char_id"]
    material_id = material["char_id"]
    if material_id == target_id:
        return True
    # Original client protocol field `rarity_id` carries the star definition ID.
    star_id = target["param"].get("rarity_id")
    if type(star_id) is not int or not 0 <= star_id <= MAX_INT:
        raise ValueError("invalid target star definition id")
    game_star_id = star_id - 100 if star_id > 100 else star_id
    if 200000 <= material_id < 300000 and material_id - 200000 == target_id:
        return game_star_id <= 9999
    return any(item["chara_id"] == material_id and game_star_id <= item["rarity"]
               for item in rules["awakening_materials"])


def _read_character(transaction, user_id, identity):
    encoded = transaction.synthesis_character(user_id, *identity)
    if encoded is None:
        raise LookupError("synthesis character not owned")
    data = encoded
    character_inventory._encode_character(data)
    if (data["char_id"], data["serial_no"]) != identity:
        raise ValueError("synthesis character identity mismatch")
    return data


def _awake_level(character):
    value = character.get("awake_param", {}).get("lv")
    if type(value) is not int or not 0 <= value <= 99:
        raise ValueError("invalid character awakening")
    return value


def _material_exp(material, target, rules):
    def single(value):
        return struct.unpack("f", struct.pack("f", value))[0]

    value = rules["material_base_experience"] + int(
        single(single(material["exp"]) * single(rules["material_experience_rate"])))
    if material["param"]["em_attribute"] == target["param"]["em_attribute"]:
        value = int(single(single(value) * 1.5))
    if value > MAX_INT:
        raise OverflowError("material experience exceeds client range")
    return value


def level_data(catalog, path=None):
    if not catalog:
        raise LookupError("character catalog unavailable")
    rules = load_rules(path)
    progression = numeric_rules.load_character_progression(path)
    maximum = max(character["param"]["em_maxlv"] for character in catalog.values())
    if type(maximum) is not int or not 1 <= maximum <= 10000:
        raise ValueError("invalid maximum character level")
    experience = [numeric_rules.character_cumulative_experience_for_level(
        level, progression, maximum + 1) - 1 for level in range(2, maximum + 2)]
    star_ids = sorted({character["star_id"] for character in catalog.values()})
    # `rarity`, `rarity_id` and `rarity_name` are original client protocol keys
    # for this level-up table; internal catalog values are star definition IDs.
    return {
        "rarity": [{
            "rarity_id": star_id, "em_uptableid": 0, "em_getexprate": rules["material_experience_rate"],
            "em_base_exp": rules["material_base_experience"],
            "em_needmoneypu": rules["powerup_money_per_material"], "rarity_name": "Local",
        } for star_id in star_ids],
        "lvupNew": [{"em_uptableid": 0, "exp_array": experience}],
    }


def synthesize(path, user_id, target_id, material_ids, mode, *, catalog=None):
    if mode not in ("level", "awake", "grace"):
        raise ValueError("invalid synthesis mode")
    with database.character.character_inventory_transaction(path, write=True) as transaction:
        rules = load_rules(transaction.definition_connection())
        progression = numeric_rules.load_character_progression(transaction.definition_connection())
        if not transaction.save_exists(user_id):
            raise LookupError("player save unavailable")
        target = _read_character(transaction, user_id, target_id)
        capability = transaction.grace_capability(target["char_id"])
        materials = []
        for identity in material_ids:
            material = _read_character(transaction, user_id, identity)
            if transaction.synthesis_character_in_formation(user_id, *identity):
                raise ValueError("synthesis material is in a formation")
            if material.get("favorites") or material.get("grace"):
                raise ValueError("synthesis material is protected")
            materials.append(material)
        if not materials or len(material_ids) != len(set(material_ids)) or target_id in material_ids:
            raise ValueError("invalid synthesis materials")

        updated = copy.deepcopy(target)
        if mode == "level":
            maximum = target["param"]["em_maxlv"]
            if target["lv"] >= maximum:
                raise ValueError("character is at maximum level")
            gained = sum(_material_exp(material, target, rules) for material in materials)
            if campaign(transaction, user_id)["enableFlag"]:
                gained = gained * 3 // 2
            experience = numeric_rules.add_total_experience(target["exp"], gained)
            updated["exp"] = experience
            updated["lv"] = numeric_rules.character_level_for_total_experience(
                experience, progression, maximum)
            cost = (rules["powerup_money_per_material"] * len(materials)
                    * (1 + rules["powerup_level_cost_rate"] * (target["lv"] - 1)))
        else:
            current = _awake_level(target)
            material_levels = [_awake_level(material) for material in materials]
            cost_rate = target["awake_param"].get("cost")
            if type(cost_rate) is not int or not 0 <= cost_rate <= MAX_INT:
                raise ValueError("invalid awakening cost")
            cost = cost_rate * (current + sum(level + 1 for level in material_levels))
            if mode == "awake":
                if any(not _awake_material_allowed(target, material, rules) for material in materials):
                    raise ValueError("invalid awakening material")
                maximum = rules["awakening_max_level"]
                if current >= maximum:
                    raise ValueError("character awakening is at maximum")
                new_level = min(maximum, current + sum(level + 1 for level in material_levels))
                for key in ("hp_up", "atk_up", "rec_up"):
                    value = target["awake_param"].get(key)
                    if type(value) is not int or not 0 <= value <= MAX_INT:
                        raise ValueError("invalid awakening attribute")
                    updated["awake_param"][key] = value + (
                        new_level - current) * rules["awakening_attribute_per_level"]
                    if updated["awake_param"][key] > MAX_INT:
                        raise OverflowError("awakening attribute exceeds client range")
                updated["awake_param"]["lv"] = new_level
                updated["awake_param"]["lv_max"] = new_level >= maximum
            else:
                if any(material["char_id"] != target["char_id"] for material in materials):
                    raise ValueError("synthesis material does not match character")
                maximum = capability
                current_slots = target.get("grace_num")
                if (maximum is None or maximum <= 0 or type(current_slots) is not int
                        or not 0 <= current_slots < maximum):
                    raise ValueError("character grace capability unavailable or full")
                if any(type(m.get("grace_num")) is not int or m["grace_num"] < 0
                       or type(m.get("isGraceSynthesis")) is not bool for m in materials):
                    raise ValueError("invalid grace material")
                if any(m["grace_num"] == 0 and not m["isGraceSynthesis"] for m in materials):
                    raise ValueError("character is not a grace material")
                updated["grace_num"] = min(maximum, current_slots + sum(
                    2 if material["grace_num"] > 0 else 1 for material in materials))
                updated["param"]["em_grace_max"] = maximum

        if cost > MAX_INT:
            raise OverflowError("synthesis cost exceeds client range")
        wallet = transaction.wallet_balance(user_id)
        if wallet is None or wallet[0] < cost:
            raise ValueError("insufficient synthesis money")
        encoded = character_inventory._encode_character(updated)
        response_character = character_inventory.project_grace_capability(updated, capability)
        if catalog is not None:
            source = catalog[target["char_id"]]["param"]
            response_character["param"]["cost"] = source["cost"]
            puzzle_rules.project_skills(response_character, source)
        else:
            puzzle_rules.project_awakening(response_character["param"])
        transaction.update_wallet_balance(user_id, wallet[0] - cost, wallet[1])
        transaction.synthesis_update_character(user_id, *target_id, encoded)
        for identity in material_ids:
            transaction.synthesis_delete_character(user_id, *identity)
        transaction.commit()
        return {"new_param": response_character, "bonus_id": 0, "new_ryo": wallet[0] - cost}
