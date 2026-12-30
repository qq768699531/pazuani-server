"""Load provisional synthesis rules and commit inventory and wallet changes atomically."""

from secrets import randbelow

from game import server_clock
from game import character_inventory, character_definitions
from game import character_evolution
from game import character_growth
from game import grace
from game import puzzle_rules
import database
import database.activities
import database.character
from database import definitions as definition_database
from database.core import shared_reader
from game import numeric_rules
from game.domain import synthesis, training_cats
from game.domain.numeric_rules import MAX_CLIENT_INT as MAX_INT


# Mobile01 (2012) describes one 1.5x roll per batch. The probability is
# provisional. MyPageCharaPowerUp reads the outcome from bonus_id.
BIG_SUCCESS_PERCENT = 10


def campaign(tx, user):
    # Project rule: three weekday-event wins unlock the last 48 hours of this cycle.
    now = server_clock.unix_seconds()
    end = server_clock.week_end(now)
    left = end - now
    activities = database.activities.Activities(tx.definition_connection())
    active = (left <= 172800 and activities.value(user, "weekday.cycle") == end
              and activities.value(user, "weekday.wins") >= 3)
    return dict(enableFlag=active, rate=synthesis.SALE_RATE if active else 1.0, last_second=left if active else 0)


def load_rules(path):
    rules = definition_database.read_rules(path,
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


def _read_character(transaction, user_id, identity):
    # UICommonCharaList.SetStatus 0x743F14–0x743FA8 disables both sides of
    # ordinary synthesis for foxes, including copies that do not carry orbs.
    if identity[0] in grace.FOX_IDS:
        raise LookupError("fox cannot participate in ordinary synthesis")
    encoded = transaction.synthesis_character(user_id, *identity)
    if encoded is None:
        raise LookupError("synthesis character not owned")
    data = encoded
    character_inventory.encode_character(data)
    if (data["char_id"], data["serial_no"]) != identity:
        raise ValueError("synthesis character identity mismatch")
    return data


def level_data(catalog, path):
    if not catalog:
        raise LookupError("character catalog unavailable")
    rules = load_rules(path)
    progression = numeric_rules.load_character_progression(path)
    stars = {}
    maximum = 0
    for character in catalog.values():
        cap = character["param"]["em_maxlv"]
        if type(cap) is not int or not 1 <= cap <= 10000:
            raise ValueError("invalid maximum character level")
        maximum = max(maximum, cap)
        star_id, level = character["star_id"], character["star_level"]
        if (type(star_id) is not int or not 0 <= star_id <= MAX_INT
                or type(level) is not int or not 1 <= level <= MAX_INT
                or stars.setdefault(star_id, level) != level):
            raise ValueError("invalid character star definition")
    # v63000 LvupNew.getExp (0x6D6BAC) adds one at index lv-2.
    # getExpRate (0x6D6FE8) also queries lv+1 at the highest level.
    experience = [numeric_rules.character_cumulative_experience_for_level(
        level, progression, maximum + 1) - 1 for level in range(2, maximum + 2)]
    materials = {}
    for key in training_cats.PROFILES.keys() & catalog.keys():
        unit = catalog[key]
        base = training_cats.base_experience(key, unit["param"])
        if base is not None:
            special = training_cats.RARITY_OFFSET + unit["star_id"]
            if special in stars:
                raise ValueError("duplicate material star definition")
            stars[special] = unit["star_level"]
            materials[special] = base
    return {
        "rarity": [{
            "rarity_id": star_id, "em_uptableid": 0, "em_getexprate": rules["material_experience_rate"],
            "em_base_exp": materials.get(star_id, rules["material_base_experience"]),
            "em_needmoneypu": rules["powerup_money_per_material"],
            "em_needmoneyev": character_evolution.FEE, "rarity_name": f"★{stars[star_id]}",
        } for star_id in sorted(stars)],
        "lvupNew": [{"em_uptableid": 0, "exp_array": experience}],
    }


# 普通强化按整批判大成功，新增经验向下取整，费用折扣按整批向上取整。
# 开槽另走 MaterialList.addToGraceNum (0x7517A0)，有槽素材计两格，超限仍消耗素材。
def synthesize(path, user_id, target_id, material_ids, mode, *, catalog=None):
    if mode not in ("level", "awake", "grace"):
        raise ValueError("invalid synthesis mode")
    with database.character.character_inventory_transaction(path, write=True) as transaction:
        # Evolution also needs the save and synthesis rules, in this order.
        # Keep rule edits out until commit without blocking other readers.
        if not transaction.save_exists(user_id):
            raise LookupError("player save unavailable")
        definitions = shared_reader(transaction.definition_connection())
        rules = load_rules(definitions)
        progression = numeric_rules.load_character_progression(definitions)
        target = _read_character(transaction, user_id, target_id)
        capability = transaction.grace_capability(target["char_id"])
        starter_id = transaction.starter_character(user_id)[0]
        materials = []
        for identity in material_ids:
            if identity == (starter_id, 0):
                raise LookupError("starter cannot be a synthesis material")
            material = _read_character(transaction, user_id, identity)
            if transaction.synthesis_character_in_formation(user_id, *identity):
                raise ValueError("synthesis material is in a formation")
            if material.get("favorites"):
                raise character_inventory.FavoriteError("favorite material")
            if material.get("grace"):
                raise ValueError("synthesis material is protected")
            if mode == "grace" and capability and material["char_id"] == target["char_id"]:
                # The same per-definition capability drives both the material list and consumption.
                material["isGraceSynthesis"] = True
            materials.append(material)
        if not materials or len(material_ids) != len(set(material_ids)) or target_id in material_ids:
            raise ValueError("invalid synthesis materials")

        big_success = mode == "level" and randbelow(100) < BIG_SUCCESS_PERCENT
        updated, cost = synthesis.calculate(
            target, materials, mode, rules, progression, capability=capability,
            campaign_active=mode == "level" and campaign(transaction, user_id)["enableFlag"],
            big_success=big_success)
        if mode == "level" and updated["lv"] == updated["param"]["em_maxlv"]:
            # Stored exp is also the next synthesis's material value. Do not
            # carry excess experience through a chain of max-level recruits.
            maximum = updated["lv"]
            updated["exp"] = numeric_rules.character_cumulative_experience_for_level(maximum, progression, maximum)
        wallet = transaction.wallet_balance(user_id)
        if wallet is None or wallet[0] < cost:
            raise ValueError("insufficient synthesis money")
        if catalog is not None:
            character_definitions.project_awake_model(updated["awake_param"], catalog[target["char_id"]])
        encoded = character_inventory.encode_character(updated)
        response_character = character_inventory.project_grace_capability(updated, capability)
        if catalog is not None:
            source = catalog[target["char_id"]]["param"]
            response_character["param"]["book_no"] = source["book_no"]
            response_character["param"]["cost"] = source["cost"]
            response_character["param"].update(character_growth.player_rates(source))
            puzzle_rules.project_skills(response_character, source)
        else:
            puzzle_rules.project_awakening(response_character["param"], definition_database.awakening_rules(definitions))
        transaction.update_wallet_balance(user_id, wallet[0] - cost, wallet[1])
        transaction.synthesis_update_character(user_id, *target_id, encoded)
        for identity in material_ids:
            transaction.synthesis_delete_character(user_id, *identity)
        transaction.commit()
        return {"new_param": response_character, "bonus_id": int(big_success), "new_ryo": wallet[0] - cost}
