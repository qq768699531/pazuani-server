"""Compose the v63000 response templates from local state."""
from copy import deepcopy

import character_evolution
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
import story_progress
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
    other = tx.account(target)
    if not friends.is_helper(tx, user, other):
        raise LookupError("unknown helper")
    before = tx.value(user, "friend")
    limit = shop_limits.FRIEND_POINT_LIMIT
    if tx.value(user, f"help.{target}", -1) != day:
        tx.put(user, f"help.{target}", day)
        tx.add(user, "friend", 10, limit)
        tx.add(user, "helpers" if other in tx.friends(user) else "wanderers", 1)
        tx.add(user, "support_pending", tx.value(user, "friend")-before)
    new = tx.value(user, "friend")
    return dict(friend_p_add=new-before, friend_p_new=new, friend_p_max=limit)


def draw_panels(tx, user, catalog, configs, now, data):
    # 测试兼容规则。仅展示开放且仍有可用定义的页签。
    def available(kind):
        return kind in configs and configs[kind].is_open(now)

    def panel(kind, **params):
        config = configs[kind]
        return dict(title=config.title, txt=config.description, start_date=config.starts_at or 0,
                    end_date=config.ends_at or 0, campaignTimer=0, pictureName="", **params)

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
        tab = panel(kind, defCost=count * 10, nowCost=count * 10,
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
    # StepUpGacha.setParam reads all five string slots, even for a smaller pool.
    items = [f'★{catalog[key]["param"]["rarity_id"]} {catalog[key]["param"]["em_name"]}'
             for key in pool[:5]]
    items.extend([""] * (5 - len(items)))
    step = tx.value(user, kind) % 3 + 1
    return dict(num=gacha.ticket_draws(tx, user, kind, now), title=config.title,
                 txt=config.description, defCost=10,
                 nowCost=10, campaignTimer=0, pictureName="", start_date=config.starts_at or 1, end_date=config.ends_at or server_clock.week_end(),
                 step=step, stepMax=step == 3, nextStepMax=step == 2, select_stepup=True,
                 gacha_id=group, real_gacha_id=group, chara_model_id=featured["model_id"], price=10,
                 numRare=int(step == 3), doubleBonus=0, items=items, dataTableId=group,
                 em_attribute=featured["em_attribute"], rarity_id=featured["rarity_id"],
                 # Ticket.reflectionData reads [0] even without a known evolution.
                 evoCharaModelIdList=[featured["model_id"]])


def _open_draw_tab(tx, action, enabled, catalog):
    now = server_clock.unix_seconds()
    configs = tx.draw_configs()
    tabs = {0: "boss"} if action == "boss_get_gacha_param" else gacha.steps(configs)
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
            group, kind, config, candidates, enabled = _open_draw_tab(tx, action, enabled, catalog)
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
        if action == "boss_get_gacha_param":
            char = number(data, "chara_id")
            if char not in candidates:
                # 测试兼容：战后可查询未开放或名单外的目标，空面板不授予抽取资格。
                return view
            panel = gacha.material_panel(tx, user, "boss", server_clock.unix_seconds())
            return dict(cost=panel["nowCost"], stock=panel["num"], web_page_view_chara_id=char)
        if action == "evo_chara":
            routes = character_evolution.routes(catalog)
            return {"em_id_array": [{"em_id": k} for k in sorted(tx.ownership(user)) if k in routes]}
        if action == "adv_part_chara_get":
            return story_progress.acquired(db, user, data, tx.ownership(user), catalog)
        if action.startswith(("quest", "sugoroku", "use_bp_")):
            return event_boards.handle(db, tx, user, action, data, view, party[0] if party else None)
        if action == "awake_event":
            char = battles.enemy(tx, user, "awake", tx.value(user, "awake.wins"), catalog)
            return event_views.handle(tx, user, action, data, view, party, catalog[char]["param"])
        return event_views.handle(tx, user, action, data, view, party)
