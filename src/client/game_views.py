"""Compose the v63000 response templates from local state."""
import json
from copy import deepcopy

import database.activities
import database.character
import database.gift_store
from client import action_fields
from client.simulated_catalog import VIEWS
from game import character_evolution, gacha, missions, server_clock, shop_catalog, story_progress
from game.event_boards import number


def character_boosts(rows):
    # The remaining CharaBoostData fields do not enable attack multipliers in these modes.
    return {"boost_list": [
        dict(row, awake_stage=False, sugoroku_dice=False, sugoroku_dice_weak=0,
             quest_move=False, quest_encount=False, quest_boss_kill=False,
             quest_poison_damage=False, quest_magma_damage=False, medal=False)
        for row in rows
    ]}


def _invite(tx, user, data):
    day = server_clock.unix_seconds() // 86400
    raw = data.get("mobafriend")
    if not isinstance(raw, str):
        raise ValueError("expected serialized Mobage IDs")
    ids = json.loads(raw)
    if not isinstance(ids, list) or len(ids) > 100 or any(
            type(i) is not int or not 0 < i < 2**31 for i in ids):
        raise ValueError("invalid invite list")
    # INetReqAddInviteMobatomoList reports the SDK selection. No outbound messages.
    log = tx.snapshot(user, "mobage.invites")
    previous = log["ids"] if log and log["day"] == day else []
    selected = sorted(set(previous).union(ids))
    if len(selected) > 100:
        raise LookupError("daily invite limit")
    if selected != previous:
        tx.store(user, "mobage.invites", dict(day=day, ids=selected))
    return {"moba_num": len(selected)}


def visible_period(config, now):
    # CPanelBase.SetData (0x56DD38–0x56DE48) only replaces the scene's
    # date text if both values are positive. This is display data only.
    end = server_clock.week_end(now)
    return dict(start_date=config.starts_at or end - 604800, end_date=config.ends_at or end)


def draw_panels(tx, user, catalog, configs, now, data):
    # 项目规则。仅展示开放且仍有可用定义的页签。
    def available(kind):
        return kind in configs and configs[kind].is_open(now)

    def panel(kind, **params):
        config = configs[kind]
        # The limited friend label also requires CFriendPanel.checkCampaign
        # (discount, timer or lunch, 0x574424 and 0x5790C0–0x579120).
        dates = (visible_period(config, now) if kind == "limited_friend"
                 else dict(start_date=config.starts_at or 0, end_date=config.ends_at or 0))
        return dict(title=config.title, txt=config.description, campaignTimer=0, pictureName="", **dates, **params)

    friend = "limited_friend" if available("limited_friend") else "friend"
    if available(friend):
        params = gacha.material_panel(tx, user, friend, now)
        data["friend"].update(panel(friend, **params), limited=int(friend == "limited_friend"))
    for kind in ("gold", "silver", "black", "wonder"):
        if available(kind):
            data[kind].update(panel(kind, **gacha.material_panel(tx, user, kind, now)))
    for group, (kind, count, item) in gacha.BILL_TABS.items():
        if not available(kind):
            continue
        tab = panel(kind, defCost=0, nowCost=0,
                    num=gacha.ticket_draws(tx, user, kind, now) if item else 0)
        tab["maturi_txt"] = ""
        if kind in ("rare", "rare_10"):
            tab["firstTimer"] = 0
        elif kind == "sengoku":
            tab["first_discount"] = 0
        elif kind == "absolute":
            tab["gacha_id"] = group
        data[kind] = tab
    steps = []
    for group, kind in gacha.steps(configs).items():
        if configs[kind].is_open(now):
            tab = stepup(tx, user, catalog, configs[kind], group, now)
            if tab:
                steps.append(tab)
    data["stepup"] = steps or None


def stepup(tx, user, catalog, config, group, now):
    kind = gacha.step_kind(group)
    pool = gacha.configured_pool(tx, catalog, kind)[0]
    if not pool:
        # The APK treats any non-null list as an active panel and reads stepup[0].
        return None
    featured = catalog[pool[0]]["param"]
    # The APK renders step+1 (0x588DE0, 0x58A09C). numRare is the
    # number of draws in message 284, independent of the guarantee flag.
    step = tx.value(user, kind) % len(gacha.STEP_KEYS)
    # StepUpGacha.setParam reads all five おまけ slots, including blank ones.
    key = gacha.STEP_KEYS[step]
    item = database.gift_store.items(tx.definition_connection()).get(key)
    if not item or item[0] != key or not item[1]:
        return None
    items = [f"{item[1]}×1", "", "", "", ""]
    return dict(num=gacha.ticket_draws(tx, user, kind, now), title=config.title,
                 txt=config.description, defCost=0,
                 nowCost=0, campaignTimer=0, pictureName="", **visible_period(config, now),
                 step=step, stepMax=step == 2, nextStepMax=step == 1, select_stepup=True,
                 gacha_id=group, real_gacha_id=group, chara_model_id=featured["model_id"], price=0,
                 numRare=1, doubleBonus=0, items=items, dataTableId=group,
                 em_attribute=featured["em_attribute"], rarity_id=featured["rarity_id"],
                 # Ticket.reflectionData reads [0] even without a known evolution.
                 evoCharaModelIdList=[featured["model_id"]])


def _open_draw_tab(tx, enabled, catalog):
    now = server_clock.unix_seconds()
    configs = tx.draw_configs()
    tabs = gacha.steps(configs)
    for group, kind in tabs.items():
        config = configs.get(kind)
        if enabled and config and config.is_open(now):
            candidates = gacha.configured_pool(tx, catalog, kind)[0]
            if candidates:
                break
    else:
        return 0, "stepup", None, [], False
    return group, kind, config, candidates, enabled


def handle(db, user, action, data, catalog, enabled):
    if action == "boss_get_gacha_param":
        return gacha.boss_panel(db, user, catalog, number(data, "chara_id"), data.get("area_id"))
    view = deepcopy(VIEWS.get(action, {}))
    with database.activities.transaction(db) as tx:
        if action == "shop_item":
            item = data.get("item_id", -1)
            if type(item) is not int or item != -1:
                raise ValueError("invalid shop request")
            return {"shop_items": shop_catalog.items(tx.definition_connection())}
        if action in ("gacha_param", "get_select_stepup_gacha"):
            group, kind, config, candidates, enabled = _open_draw_tab(tx, enabled, catalog)
        if not tx.save_exists(user):
            raise LookupError("missing save")
        if action == "shop_lucky_bag":
            return shop_catalog.bags(tx, user, server_clock.unix_seconds())
        if action == "shop_lucky_bag_contents":
            return shop_catalog.contents(tx, user, number(data, "bag_id"), server_clock.unix_seconds())
        if action == "moba_req":
            return _invite(tx, user, data)
        if action == "mission":
            return missions.sheet(tx, user)
        if action == "gacha_param":
            view.update(friend_p=tx.value(user, "friend"), syousyu=tx.item_count(user, 3),
                        daisyousyu=tx.item_count(user, 4), campaign=dict(active=enabled,
                        txt=config.description if enabled else "休止中"))
            now = server_clock.unix_seconds()
            configs = tx.draw_configs()
            for pool in ("limited_friend", "friend"):
                if (pool in configs and configs[pool].is_open(now) and catalog
                        and gacha.configured_pool(tx, catalog, pool)[0]):
                    params = gacha.material_panel(tx, user, pool, now)
                    view["cost"].update(friendDef=params["defCost"], friendNow=params["nowCost"],
                                        lunch=params["lunch"])
                    break
            view["cost"].update(spDef=10, spNow=10, tenDef=100, tenNow=100,
                                firstSp=not tx.value(user, kind))
            return view
        if action == "get_select_stepup_gacha":
            return {"select_step_up_gacha_id": group if enabled else 0}
        if action == "evo_chara":
            inv = database.character.CharacterInventoryTransaction(tx.definition_connection())
            routes = character_evolution.available(inv, user, catalog)
            return {"em_id_array": [{"em_id": k} for k in sorted(routes)]}
        if action == "adv_part_chara_get":
            return story_progress.acquired(db, user, action_fields.story_characters(data), tx.ownership(user), catalog)
        raise LookupError("unknown view")
