"""Compose the v63000 response templates from local state."""
import json
from copy import deepcopy

from client import action_fields
from client.simulated_catalog import VIEWS
from game import draw_panels, draw_pools, gacha, play_actions, server_clock
from game.request_fields import number


def character_boosts(rows):
    # The remaining CharaBoostData fields do not enable attack multipliers in these modes.
    return {"boost_list": [
        dict(row, awake_stage=False, sugoroku_dice=False, sugoroku_dice_weak=0,
             quest_move=False, quest_encount=False, quest_boss_kill=False,
             quest_poison_damage=False, quest_magma_damage=False, medal=False)
        for row in rows
    ]}


def _invite_ids(data):
    raw = data.get("mobafriend")
    if not isinstance(raw, str):
        raise ValueError("expected serialized Mobage IDs")
    ids = json.loads(raw)
    if not isinstance(ids, list) or len(ids) > 100 or any(
            type(i) is not int or not 0 < i < 2**31 for i in ids):
        raise ValueError("invalid invite list")
    return ids


def visible_period(config, now):
    # CPanelBase.SetData (0x56DD38–0x56DE48) only replaces the scene's
    # date text if both values are positive. This is display data only.
    end = server_clock.week_end(now)
    return dict(start_date=config.starts_at or end - 604800, end_date=config.ends_at or end)


def draw_parameters(db, user, catalog):
    panels = draw_panels.for_player(db, user, catalog)
    configs, now = panels.configs, panels.now
    data = gacha.parameters(db, configs, now)

    def panel(kind, **params):
        config = configs[kind]
        # The limited friend label also requires CFriendPanel.checkCampaign
        # (discount, timer or lunch, 0x574424 and 0x5790C0–0x579120).
        dates = (visible_period(config, now) if kind == "limited_friend"
                 else dict(start_date=config.starts_at or 0, end_date=config.ends_at or 0))
        return dict(title=config.title, txt=config.description, campaignTimer=0, pictureName="", **dates, **params)

    friend = gacha.friend_kind(panels.materials)
    if friend in panels.materials:
        data["friend"].update(panel(friend, **panels.materials[friend]), limited=int(friend == "limited_friend"))
    for kind in ("gold", "silver", "black", "wonder"):
        if kind in panels.materials:
            data[kind].update(panel(kind, **panels.materials[kind]))
    for group, (kind, _, _) in gacha.BILL_TABS.items():
        if kind not in panels.tickets:
            continue
        # 「召集」留档：硬币价签与下方持券数独立，不改变本地订单结算。
        price = {"rare": 300, "rare_10": 3000}.get(kind, 0)
        tab = panel(kind, defCost=price, nowCost=price, num=panels.tickets[kind])
        tab["maturi_txt"] = ""
        if kind in ("rare", "rare_10"):
            tab["firstTimer"] = 0
        elif kind == "sengoku":
            tab["first_discount"] = 0
        elif kind == "absolute":
            tab["gacha_id"] = group
        data[kind] = tab
    # The APK reads stepup[0] for any non-null list.
    data["stepup"] = [stepup(now, *step) for step in panels.steps] or None
    kind = panels.shared
    if kind:
        config = configs[kind]
        panel = data["box"]
        # CMyPageGachaPageFriend.gachaTopIn (0x5772F0) binds the
        # shared panel without hiding its date label, even on re-entry.
        panel.update(title=config.title, txt=config.description, **visible_period(config, now))
        # v63000 的 boxMode 控制自动按钮，boxReset 控制同一位置的补充按钮。
        if kind == "box":
            # gachaTopIn_box (0x57AA08–0x57AA30) renders an empty
            # medalName as "-----". The client's 魂箱 costs zero here.
            panel.update(boxMode=0, boxReset=1, medalName="魂", numRemain=min(10, panels.box_size),
                         nowCost=0, defCost=0,
                         numExec=int(panels.can_draw),
                         soldOut=int(not panels.box_size))
        else:
            panel.update(boxMode=1, boxReset=0, medalName=draw_pools.MEDAL_POOLS[kind],
                         numRemain=0, soldOut=0, **panels.materials[kind])
    return data


def stepup(now, config, group, step, featured, evolved, name, tickets):
    # The APK renders step+1 (0x588DE0, 0x58A09C). numRare is the
    # number of draws in message 284, independent of the guarantee flag.
    # StepUpGacha.setParam reads all five おまけ slots, including blank ones.
    items = [f"{name}×1", "", "", "", ""]
    return dict(num=tickets, title=config.title,
                 txt=config.description, defCost=0,
                 nowCost=0, campaignTimer=0, pictureName="", **visible_period(config, now),
                 step=step, stepMax=step == 2, nextStepMax=step == 1, select_stepup=True,
                 gacha_id=group, real_gacha_id=group, chara_model_id=featured["model_id"], price=0,
                 numRare=1, doubleBonus=0, items=items, dataTableId=group,
                 em_attribute=featured["em_attribute"], rarity_id=featured["rarity_id"],
                 evoCharaModelIdList=evolved)


def handle(db, user, action, data, catalog, enabled):
    if action == "boss_get_gacha_param":
        return gacha.boss_panel(db, user, catalog, number(data, "chara_id"), data.get("area_id"))
    if action == "gacha_param":
        config, params, points, tickets, special, first = gacha.summary(db, user, catalog if enabled else None)
        view = deepcopy(VIEWS[action])
        view.update(friend_p=points, syousyu=tickets, daisyousyu=special,
                    campaign=dict(active=config is not None, txt=config.description if config else "休止中"))
        if params:
            view["cost"].update(friendDef=params["defCost"], friendNow=params["nowCost"], lunch=params["lunch"])
        view["cost"].update(spDef=10, spNow=10, tenDef=100, tenNow=100, firstSp=first)
        return view
    if action == "get_select_stepup_gacha":
        group = gacha.summary(db, user, catalog if enabled else None, selection_only=True)
        return {"select_step_up_gacha_id": group}
    if action == "shop_item":
        item = data.get("item_id", -1)
        if type(item) is not int or item != -1:
            raise ValueError("invalid shop request")
    if action == "moba_req":
        data = _invite_ids(data)
    elif action == "adv_part_chara_get":
        data = action_fields.story_characters(data)
    return play_actions.view(db, user, action, data, catalog)
