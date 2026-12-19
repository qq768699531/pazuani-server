"""Compose the v63000 response templates from local state."""
from copy import deepcopy

import database.activities
import battles
import event_boards
import event_views
import friends
import gacha
import missions
import server_clock
import shop_catalog
import shop_limits
from event_boards import number
from simulated_catalog import VIEWS


def _social(tx, user, action, data):
    day = server_clock.unix_seconds() // 86400
    if action == "moba_req":
        ids = data.get("mobafriend", [])
        if not isinstance(ids, list) or len(ids) > 100 or any(
                not isinstance(i, str) or not i or len(i) > 128 for i in ids):
            raise ValueError("invalid invite list")
        if tx.value(user, "invite_day") != day:
            tx.put(user, "invite_day", day)
            tx.put(user, "invites", len(set(ids)))
        return {"moba_num": tx.value(user, "invites")}
    target = number(data, "tgtId")
    if number(data, "myId", tx.public_id(user)) != tx.public_id(user):
        raise LookupError("wrong player")
    if tx.account(target) not in tx.friends(user):
        raise LookupError("unknown helper")
    before = tx.value(user, "friend")
    limit = shop_limits.FRIEND_POINT_LIMIT
    if tx.value(user, f"help.{target}", -1) != day:
        tx.put(user, f"help.{target}", day)
        tx.add(user, "friend", 10, limit)
        tx.add(user, "helpers", 1)
        tx.add(user, "support_pending", tx.value(user, "friend")-before)
    new = tx.value(user, "friend")
    return dict(friend_p_add=new-before, friend_p_new=new, friend_p_max=limit)


def stepup(tx, user, catalog, config):
    pool = gacha.configured_pool(tx, catalog, "stepup")[0]
    if not pool:
        # The APK treats any non-null list as an active panel and reads stepup[0].
        return None
    featured = catalog[pool[0]]["param"]
    # StepUpGacha.setParam reads all five string slots, even for a smaller pool.
    items = [f'★{catalog[key]["param"]["rarity_id"]} {catalog[key]["param"]["em_name"]}'
             for key in pool]
    items.extend([""] * (5 - len(items)))
    step = tx.value(user, "stepup") % 3 + 1
    return [dict(num=tx.item_count(user, gacha.STEPUP_TICKET), title=config.title,
                 txt=config.description, defCost=10,
                 nowCost=10, campaignTimer=0, pictureName="", start_date=config.starts_at or 1, end_date=config.ends_at or server_clock.week_end(),
                 step=step, stepMax=step == 3, nextStepMax=step == 2, select_stepup=True,
                 gacha_id=1, real_gacha_id=1, chara_model_id=featured["model_id"], price=10,
                 numRare=int(step == 3), doubleBonus=0, items=items, dataTableId=1,
                 em_attribute=featured["em_attribute"], rarity_id=featured["rarity_id"],
                 # Ticket.reflectionData reads [0] even without a known evolution.
                 evoCharaModelIdList=[featured["model_id"]])]


def handle(db, user, action, data, catalog, enabled):
    view = deepcopy(VIEWS.get(action, {}))
    if action == "shop_item":
        return {"shop_items": shop_catalog.items()}
    if action == "shop_lucky_bag_contents":
        return shop_catalog.contents(number(data, "bag_id"))
    if action in ("quest", "sugoroku", "awake_event"):
        party = friends._party(db, user, catalog)
        if not party:
            raise LookupError("empty party")
    else:
        party = []
    with database.activities.transaction(db) as tx:
        if action in ("gacha_param", "get_select_stepup_gacha", "boss_get_gacha_param"):
            kind = "boss" if action == "boss_get_gacha_param" else "stepup"
            config = tx.draw_config(kind)
            enabled = enabled and config.is_open(server_clock.unix_seconds())
            candidates = gacha.configured_pool(tx, catalog, kind)[0] if enabled else []
            enabled = bool(candidates)
        if not tx.save_exists(user):
            raise LookupError("missing save")
        if action == "shop_lucky_bag":
            result = shop_catalog.bags()
            for bag in result["m_bag_list"]:
                bag["purchase_num"] = tx.value(user, f"bag.{bag['id']}")
            return result
        if action in ("moba_req", "support_bonus"):
            return _social(tx, user, action, data)
        if action == "mission":
            return missions.sheet(tx, user)
        if action == "gacha_param":
            view.update(friend_p=tx.value(user, "friend"), syousyu=tx.item_count(user, 3),
                        daisyousyu=tx.item_count(user, 4), campaign=dict(active=enabled,
                        txt=config.description if enabled else "休止中"))
            view["cost"].update(spDef=10, spNow=10, tenDef=100, tenNow=100,
                                firstSp=not tx.value(user, "stepup"))
            return view
        if action == "get_select_stepup_gacha":
            return {"select_step_up_gacha_id": int(enabled)}
        if action == "boss_get_gacha_param":
            char = number(data, "chara_id")
            if char not in candidates:
                raise LookupError("unavailable boss")
            return dict(cost=30, stock=tx.value(user, "friend"), web_page_view_chara_id=char)
        if action == "evo_chara":
            return {"em_id_array": [{"em_id": k} for k in sorted(tx.ownership(user)) if k in (catalog or {})]}
        if action == "adv_part_chara_get":
            ids = data.get("chara_id_list", [])
            if not isinstance(ids, list) or any(type(k) is not int for k in ids):
                raise ValueError("invalid character list")
            owned = tx.ownership(user)
            names = [catalog[k]["param"]["em_name"] for k in dict.fromkeys(ids)
                     if k in owned and k in (catalog or {})]
            return dict(isAdvPartGet=bool(names), stageNameList=["演習場"]*len(names), charaNameList=names)
        if action.startswith(("quest", "sugoroku", "use_bp_")):
            return event_boards.handle(tx, user, action, data, view, party[0] if party else None, catalog)
        if action == "awake_event":
            char = battles.enemy(tx, user, "awake", tx.value(user, "awake.wins"), catalog)
            return event_views.handle(tx, user, action, data, view, party, catalog[char]["param"])
        return event_views.handle(tx, user, action, data, view, party)
