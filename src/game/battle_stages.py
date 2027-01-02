"""Shared stage listings, encounter parameters and timed offers."""
from game import gacha, puzzle_rules, server_clock
from game.domain.numeric_rules import is_client_int


# Inferred from the 2012 player report. Hours are UTC, labels are the
# original MyPage messages for the two kinds of ordinary stage bonus.
EVENING = {"money": (11, "獲得金額倍増"), "daruma": (12, "ドロップ率アップ")}


def profile(source, book):
    card = source["battle_profile"]
    if card["book_no"] != book or card["model_id"] != source["model_id"]:
        raise ValueError("campaign profile does not match model")
    return card


def enemy_param(enemy, catalog):
    source = catalog[enemy["chara_id"]]
    param = dict(source["param"], em_race=1)
    fixed = "hp" in enemy or "attack" in enemy
    if "start_turns" in enemy and not is_client_int(enemy["start_turns"], 1):
        raise ValueError("invalid initial attack countdown")
    if fixed and ("source_no" not in enemy or not is_client_int(enemy["hp"], 1) or not is_client_int(enemy["attack"], 1)):
        raise ValueError("incomplete battle attributes")
    if "source_no" in enemy:
        if not is_client_int(enemy["source_no"], 1) or not is_client_int(enemy["turns"], 1):
            raise ValueError("invalid campaign profile")
        # A source number never selects a unit. Both the requested character
        # and its catalog model must agree with the reference.
        card = profile(source, enemy["source_no"])
        # Balance only the encounter copy against the three starters.
        if fixed:
            # The FC2 route includes enemies above the level cap of an
            # obtainable unit. Only the battle copy has independent stats.
            hp, attack = enemy["hp"], enemy["attack"]
            param["em_maxlv"] = max(enemy["lv"], param["em_maxlv"])
        else:
            hp = min(card["hp"], 35 * enemy["lv"])
            attack = min(card["attack"], 16 * enemy["lv"])
        # Honor reviewed names (including alternate spellings) when the
        # catalog and the profile identify the same collection entry.
        name = source["name"] if source["collection_no"] == enemy["source_no"] else card["name"]
        # BattleSlot adds (lv - 1) * rate even when the endpoints match.
        growth = 0.0 if fixed else 1.0
        param.update(em_name=name, em_attribute=card["attribute"],
                     em_cnt=enemy["turns"], atk_num=1, em_def=0, em_defrate=growth,
                     em_hpmini=hp, em_hpmax=hp, em_hpnow=hp, em_hprate=growth,
                     em_atmini=attack, em_atmax=attack, em_atrate=growth)
    return param


def capture_offer(tx, user, row, catalog, rates):
    if not row.get("capture_percent"):
        return None
    boss = row["enemies"][-1]
    try:
        price, _, _, _ = gacha.boss_pool(tx, catalog, boss["chara_id"], server_clock.unix_seconds())
    except LookupError:
        # A missing or closed pool only removes the capture offer, not the stage.
        return None
    chance = 1.0 if not tx.value(user, f"battle.clear.{row['area_id']}") else row["capture_percent"]/100
    return dict(chance=puzzle_rules.boss_chance(rates, chance),
                free=price == 0 or gacha.boss_free(tx, user, boss["chara_id"]))


def _stage_event(row, now):
    kind = row.get("evening_bonus")
    if not kind:
        return None
    hour, title = EVENING[kind]
    remaining = (hour + 1) * 3600 - now % 86400
    if not 0 < remaining <= 3600:
        return None
    return dict(eventtype_name=title, eventtype_txt=title, darumarate=2.0 if kind == "daruma" else 1.0,
                ryorate=2.0 if kind == "money" else 1.0, exprate=1.0, area_ryorate=1.0, puzzle_mission_difficulty=0,
                last_second=remaining)


def apply_bonus(row, rates):
    # Fold into the server-side snapshot once, before integer rounding of
    # preview/drop rates. An already issued sequence keeps its original rates.
    event = _stage_event(row, server_clock.unix_seconds())
    if not event:
        return row, rates
    if row["evening_bonus"] == "money":
        return dict(row, money=row["money"] * 2), rates
    return row, dict(rates, daruma=rates.get("daruma", 10000) * 2)


def listing(tx, user, rows, stage=None, *, catalog=None):
    cleared = {area for area in rows if tx.value(user, f"battle.clear.{area}")}
    now = server_clock.unix_seconds()
    stages, areas = {}, []
    for area, row in rows.items():
        key = row["stage_id"]
        if row.get("locked") or not cleared.issuperset(row["requires"]):
            continue
        offer = capture_offer(tx, user, row, catalog, {}) if catalog and row.get("capture_percent") else None
        free = int(bool(offer and offer["free"]))
        if stage is None:
            if key not in stages:
                done = all(i in cleared for i, r in rows.items() if r["stage_id"] == key)
                stages[key] = dict(stage_id=key, stage_name=row["stage_name"], adv_part_id=row["adv_part_id"],
                                   clr_flag=int(done), new_flag=int(not done), event_inf=_stage_event(row, now),
                                   get_item_id=0, get_item_num=0, cam_end_date=0, gacha_free=0,
                                   icon_type=0, used_key_type=0, used_key_num=0, minute_limit=0,
                                   only_onceday=0, mode_grace=0)
            if free:
                stages[key]["gacha_free"] = free
        elif stage == key:
            areas.append(dict(area_id=area, area_name=row["area_name"],
                              area_consumption=row["area_consumption"], num_battle=len(row["enemies"]),
                              clr_flag=int(area in cleared), new_flag=int(area not in cleared), gacha_free=free))
    return list(stages.values()) if stage is None else areas
