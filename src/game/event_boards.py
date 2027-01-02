"""Signed v63000 board rolls and friend presents."""
# 第 71 回玩家记录确认同格奖励和免费重掷，录像见 docs/SUGOROKU_VIDEO.md。
# [资料来源](../../docs/SOURCES.md#活动与协战)

import secrets
from datetime import datetime, timezone
from secrets import randbelow as draw_reward

from database import core, gift_store
from game import character_inventory, counters, friends, gifts, numeric_rules, server_clock, wallet
from game.automatic_rewards import CHARACTER_ATTACHMENT, credit, deliver_mail

# docs/SUGOROKU_VIDEO.md。drawInit 用 pos_id 查网格，GetNextPosId 按 index 行走。
WIDTH, HEIGHT = 14, 13
ROUTE = (26, 40, 68, 82, 81, 80, 79, 93, 121, 135, 149, 163, 177, 178, 180, 182,
         168, 154, 153, 152, 151, 147, 146, 144, 142, 128, 114, 100, 101, 102, 104,
         76, 62, 61, 60, 59, 58, 57, 29, 15, 1, 2, 3, 17, 18, 20, 22, 24, 25)
SIZE = len(ROUTE)
# 存储和结算使用从 1 起的路线序号。未显示的奖励按项目拟定。
AGAIN = {2, 23}
PRESENT = {9, 10, 11, 12, 13, 17, 26, 27, 28, 34, 36, 38, 49}
FORWARD = {14, 45}
BP_ONE, BP_FULL = 5, 8
COINS = {39: 10_000_000, 40: 1_000_000, 41: 5_000_000}
GIFT = 20
# 起点后第六步，保留两处斗志恢复和免费重掷。位置为项目选择，见 docs/SUGOROKU_VIDEO.md。
SEASON_POS = 7
SEASON = "sugoroku.season"
DIE_SIDES = 6
DICE = "sugoroku.die"
FACES = "sugoroku.faces"
BONUSES = "sugoroku.bonuses"
LANDING = "sugoroku.landing"
FRIEND_CELLS = "sugoroku.friend_cells"
FRIEND_STEP = dict(uid=1, num=50, name="あに玉50個", isAnitama=True, isMoney=False)
# 71st Sugoroku player log, October 2024.
KEY_LAPS = {2: 25, 5: 26, 20: 26, 40: 27, 55: 27}
LAP_MONEY = 100


def mail_prize(tx, user, uid, title, body, amount, *, item_id=None, item_num=1, anitama=0):
    # v63000 mypage_msg 892–893 and 960–961 distinguish mail prizes from instant pickups.
    now = datetime.fromtimestamp(server_clock.unix_seconds(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    deliver_mail(tx, user, uid, title, body, now, 0, amount, anitama, item_id=item_id, item_num=item_num if item_id is not None else 0)


def lap_keys(db):
    with core.read(db) as conn:
        items = gift_store.items(conn)
    return [(lap, _key_name(items, key)) for lap, key in sorted(KEY_LAPS.items())]


def _key_name(items, key):
    item = items.get(key)
    if not item or item[0] != key or not item[1].strip():
        raise LookupError("missing board item definition")
    return item[1]


def _lap_prize(tx, lap):
    if lap == 68:
        return "幻玉×900", 0, 18, 900
    key = KEY_LAPS.get(lap)
    if key is None:
        return f"{LAP_MONEY}両", LAP_MONEY, None, 0
    name = _key_name(gift_store.items(tx), key)
    return f"{name}×1", 0, key, 1


def number(data, key, default=None):
    value = data.get(key, default)
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("invalid " + key)
    return value


def _list(data, key, *, unique=True):
    values = data.get(key)
    if (not isinstance(values, list) or len(values) > 100
            or any(type(i) is not int or not 0 < i < 2**31 for i in values)
            or (unique and len(set(values)) != len(values))):
        raise LookupError("invalid present IDs")
    return values


def _box(tx, user, mode):
    # Both 6.3.0 gift lists render name verbatim for money (0x6827D0, 0x6900E4).
    items = []
    for uid, name, sender in tx.inbox(user, mode):
        item = dict(uid=uid, name=f"{GIFT}両", num=GIFT, friend_name=name, icon_id=4,
                    isMoney=True, received_flag=False)
        if mode == "quest":
            # 0x682838 switches between a chest and the sender's name.
            reward = tx.snapshot(user, f"quest.present.{uid}")
            if not reward:
                raise LookupError("missing quest gift contents")
            item.update(name=reward["name"], num=reward["num"], icon_id=reward["icon"],
                        isMoney=not reward["char"], is_from_tresure_box=sender == user)
        elif mode == "sugoroku":
            reward = tx.snapshot(user, f"sugoroku.present.{uid}")
            if not reward:
                raise LookupError("missing board gift contents")
            item.update(name=reward["name"], num=reward["em_num"], icon_id=reward["icon"],
                        isMoney=reward["em_item_type"] == 0)
        items.append(item)
    return {mode + "_present": items, mode + "_present_num": len(items)}


def claim_presents(tx, user, mode, data, catalog=None):
    ids = _list(data, "uid_list")
    for uid in ids:
        if not tx.claim(user, mode, uid):
            raise LookupError("gift already claimed or missing")
    if mode == "quest":
        batch = character_inventory.GrantBatch(tx, user, catalog)
        for uid in ids:
            slot = f"quest.present.{uid}"
            reward = tx.snapshot(user, slot)
            if not reward:
                raise LookupError("missing quest gift contents")
            if reward["char"]:
                key = reward["char"]
                if not gifts.available(key, catalog.get(key)):
                    raise LookupError("unavailable chest reward")
                if gifts.fits(tx, user, [dict(kind="character", id=key, amount=1)], {}, {}):
                    batch.grant(key, level=1)
                else:
                    letter = f"quest-box-{uid}"
                    mail_prize(tx, user, letter, "クエスト宝物", reward["name"], 0)
                    counters.put(tx, user, CHARACTER_ATTACHMENT+letter, key)
            else:
                wallet.change(tx, user, money=reward["num"])
            tx.store(user, slot, None)
    elif mode == "sugoroku":
        for uid in ids:
            slot = f"sugoroku.present.{uid}"
            reward = tx.snapshot(user, slot)
            if not reward:
                raise LookupError("missing board gift contents")
            if reward["em_item_type"] == 0:
                wallet.change(tx, user, money=reward["em_num"])
            elif reward["em_item_type"] == 3:
                gifts.grant_item(tx, user, reward["em_id"], reward["em_num"])
            else:
                raise LookupError("invalid board gift contents")
            tx.store(user, slot, None)
    return _box(tx, user, mode)


def _deliver(tx, user, target, mode, key, box=None):
    full = len(tx.inbox(target, mode)) >= (300 if mode == "quest" else 100)
    sent = not full and tx.send(user, target, mode, key, friends._name(tx, user))
    if sent and mode == "quest":
        reward = dict(name=box["name"], num=box["param3"], icon=box["icon_id"], char=box["param2"])
        tx.insert_snapshot(target, f"quest.present.{sent}", reward)
    elif sent and mode == "sugoroku":
        tx.insert_snapshot(target, f"sugoroku.present.{sent}", box)
    return full, bool(sent)


def quest_present(tx, user, data, prefix, box):
    uid = box["uid"]
    # MyPageQuestPresentForFriendTask: optional friend, then self, then movement.
    receiver = number(data, "send_user_id")
    if receiver == friends.public_id(tx, user):
        # Self and friend have disjoint sender/recipient pairs. For self the
        # uniqueness key is the campaign-wide chest UID, independent of day.
        full, sent = _deliver(tx, user, user, "quest", uid, box)
        if sent:
            counters.put(tx, user, prefix+"boxed."+str(uid), 1)
    else:
        target = tx.registered_account(receiver)
        if box["type"] != 1 or target not in tx.friends(user):
            raise LookupError("not a friend")
        receipt = prefix + "gift." + str(uid)
        if tx.value(user, receipt):
            full, sent = False, False
        else:
            full, sent = _deliver(tx, user, target, "quest", server_clock.unix_seconds() // 86400, box)
            if sent:
                counters.put(tx, user, receipt, 1)
    return dict(_box(tx, user, "quest"), is_stock_max=full, is_not_add=not sent)


def _board_present(tx, user, data):
    grant = tx.snapshot(user, "sugoroku.gift")
    if not grant or any(type(data.get(k)) is not int or data[k] != v for k, v in grant.items() if k.startswith("em_")):
        raise LookupError("invalid board gift")
    target = tx.registered_account(number(data, "friend_id"))
    if target == user or target not in tx.friends(user):
        raise LookupError("not a friend")
    full, _ = _deliver(tx, user, target, "sugoroku", server_clock.unix_seconds() // 86400, grant)
    if not full:
        tx.store(user, "sugoroku.gift", None)
    return dict(is_stock_max=full)


def player(tx, user, catalog):
    party = friends.party_from_equipment(character_inventory.equip_data_in_transaction(tx, user, catalog))
    if not party:
        raise LookupError("empty party")
    unit = party[0]
    return dict(model_id=character_inventory.display_model(unit), attribute=unit["param"]["em_attribute"],
                user_name=friends._name(tx, user), equip=unit)


def social(transaction, user, mode, catalog, prefix):
    # Both friends may already hold their own save locks. Read the display
    # data without locking the other save. Claims still use the writer.
    tx = transaction.read_only()
    others = []
    rules = numeric_rules.load_commander_progression(tx)
    for friend in tx.friends(user):
        if not tx.value(friend, prefix + "joined"):
            continue
        other = player(tx, friend, catalog)
        other.update(user_id=friends.public_id(tx, friend), isStockMax=len(tx.inbox(friend, mode)) >= (300 if mode == "quest" else 100),
                     last_login=tx.value(friend, "login.last"), pl_maxcost=friends.limits(tx, friend, rules)[1])
        if mode == "quest":
            for field in ("pos_id_x", "pos_id_y", "search_point"):
                other[field] = tx.value(friend, prefix + field)
        else:
            other.update(pos_id=ROUTE[tx.value(friend, "sugoroku.pos", 1)-1], lap_num=tx.value(friend, "sugoroku.laps"))
        others.append(other)
    return {**_box(transaction, user, mode), mode+"_friend": others, "friend_step_param": []}


def _cloak(unit):
    # event_cards.csv：法被 LV3 的追加骰是 1～3，羽織 LV3 是 1～2。
    if any(s["em_cnatname"] == "疾風の法被LV3" for s in unit["skill"]):
        return "疾風の法被LV3"
    # 第 71 回玩家记录。按实际武将而非换装头像判定，普通与觉醒能力只计最高一级。
    levels = {f"疾風の羽織LV{i}": i for i in range(1, 6)}
    rank = max((levels.get(skill["em_cnatname"], 0) for skill in unit["skill"]), default=0)
    model = unit["param"]["model_id"]
    if model in (9171, 9491) and unit["awake_param"]["lv"] >= 99:
        return 5
    if model == 9013:
        return max(4, rank)
    if model == 9314:
        return max(2, rank)
    return rank


def dice_bonuses(tx, user, catalog, support):
    party = friends.party_from_equipment(character_inventory.equip_data_in_transaction(tx, user, catalog))
    if support and support.get("account"):
        party.append(friends.helper_leader(tx, support["account"], catalog))
    return [rank for member in party if (rank := _cloak(member))]


def throw(bonuses):
    # 录像只确认 9 颗和 7 颗。普通骰数量的累积概率为拟定值，给技能骰预留位置。
    chance = secrets.randbelow(100)
    count = 1 + sum(chance >= cutoff for cutoff in (65, 85, 93, 95, 96, 97, 98, 99))
    faces = [secrets.randbelow(DIE_SIDES) + 1 for _ in range(min(count, 9 - len(bonuses)))]
    for rank in bonuses:
        if rank == 1 and secrets.randbelow(2) == 0:
            continue
        low, high = {1: (1, 1), 2: (1, 1), 3: (1, 2), 4: (2, 2), 5: (2, 3),
                     "疾風の法被LV3": (1, 3)}[rank]
        faces.append(low + secrets.randbelow(high - low + 1))
    return faces


def roll(tx, user, bonuses):
    faces = throw(bonuses)
    # 免费重掷请求不携带落点，无法区分连续重掷与网络重发。避免同段移动再停重掷格。
    if tx.value(user, "sugoroku.again") and tx.value(user, "sugoroku.pos") + sum(faces) in AGAIN:
        faces[0] = faces[0] % DIE_SIDES + 1
    # 在胜利掷骰时锁定当期奖励，跨起点、免费重掷和重连均不换奖。
    if not tx.value(user, "sugoroku.again"):
        counters.put(tx, user, SEASON, gifts.board_character(tx, server_clock.unix_seconds()))
    tx.store(user, LANDING, None)
    tx.store(user, BONUSES, bonuses)
    tx.store(user, FACES, faces)
    counters.put(tx, user, DICE, sum(faces))
    return faces


# 6.3.0 MyPageSugorokuTop.ItemKind。玉是 GlobalWork.UserItemType.ANITAMA，
# 不进道具背包。概率为玩家确认的项目设定，见 docs/SUGOROKU_VIDEO.md。
POTS = "sugoroku.pots"
POT_WEIGHTS = ((788, 20), (789, 15), (790, 5), (0, 25), (28, 15), (3, 5), (25, 10), (26, 5))


def pot_reward(roll):
    for key, weight in POT_WEIGHTS:
        if roll < weight:
            return key
        roll -= weight
    raise ValueError("invalid pot distribution")


def _pot_cell(cell, key, catalog, items):
    if key == 0:
        return
    seasonal = cell["index"] == SEASON_POS - 1
    if seasonal or key in (788, 789, 790):
        unit = catalog.get(key)
        if not gifts.available(key, unit) or (not seasonal and unit["model_id"] != key):
            raise LookupError("missing sugoroku character")
        kind, amount, icon, name = 1, 1, unit["model_id"], unit["name"]
    elif key == 28:
        kind, amount, icon, name = 3, 50, 183, "あに玉50個"
    elif key in (3, 25, 26):
        name = _key_name(items, key)
        kind, amount, icon = 3, 1, items[key][4]
    else:
        raise LookupError("unknown pot prize")
    cell.update(effect_param1=kind, effect_param2=key, effect_param3=amount,
                effect_param4=int(kind == 1), item_num=amount, icon_id=icon, item_name=name)


def _map(tx, user, catalog, moving):
    season = tx.value(user, SEASON) if moving else gifts.board_character(tx, server_clock.unix_seconds())
    cells = [_cell(p, season) for p in range(1, SIZE + 1)]
    pots = tx.snapshot(user, POTS)
    # 原包从 map_param 显示奖励。经过起点和免费重掷仍用同一张棋盘，最终落地才清除。
    if pots is None:
        pots = {str(c["index"]): pot_reward(draw_reward(100)) for c in cells
                if c["effect_id"] == 6 and c["index"] != SEASON_POS - 1}
        tx.store(user, POTS, pots)
    items = gift_store.items(tx)
    for cell in cells:
        if cell["effect_id"] == 10 and cell["index"] == SEASON_POS - 1:
            _charm_gift(cell, items)
        if cell["effect_id"] == 6:
            key = season if cell["index"] == SEASON_POS - 1 else pots[str(cell["index"])]
            _pot_cell(cell, key, catalog, items)
    return cells


def _grant_pot(tx, user, catalog, items, cell, lap, pos):
    key, amount = cell["effect_param2"], cell["item_num"]
    uid = f"sugoroku-1-{lap}-{pos}-pot"
    title = "すごろくマス報酬"
    kind = "character" if cell["effect_param1"] == 1 else "item"
    reward = dict(kind=kind, id=key, amount=amount, level=1)
    if gifts.fits(tx, user, [reward], items, {}):
        grants = character_inventory.GrantBatch(tx, user, catalog)
        gifts.grant(tx, user, reward, grants, items, {}, server_clock.unix_seconds())
    elif kind == "character":
        mail_prize(tx, user, uid, title, cell["item_name"], 0)
        counters.put(tx, user, CHARACTER_ATTACHMENT + uid, key)
    else:
        mail_prize(tx, user, uid, title, cell["item_name"], 0, item_id=key, item_num=amount)


def _charm_gift(cell, items):
    # BV1RtWCzxEnb P4 03:32。赠品和数量见录像，固定在非活动第七格为项目决定。
    cell.update(effect_param1=3, effect_param2=17, effect_param3=3, item_num=3,
                item_name=_key_name(items, 17), icon_id=items[17][4])


def _cell(pos, season=0):
    money = COINS.get(pos, 20 * (1 + pos % 3))
    if pos in PRESENT or (pos == SEASON_POS and not season):
        effect, money = 10, GIFT
    elif pos in AGAIN:
        effect, money = 7, 0
    elif pos in FORWARD:
        effect, money = 2, 0
    elif pos in (1, BP_ONE, BP_FULL):
        effect, money = {1: 1, BP_ONE: 8, BP_FULL: 9}[pos], 0
    else:
        effect = 4 if pos in COINS else 6
    return dict(index=pos-1, pos_id=ROUTE[pos-1], mass_id=effect, effect_id=effect,
                effect_param1={2: 3, 4: money, 8: 1}.get(effect, 0), effect_param2=0,
                effect_param3=money if effect in (6, 10) else 0, effect_param4=0, effect_param5=0,
                item_num=money, icon_id=4 if money else 0,
                item_name=f"{money}両" if money else "", item_txt="")


def _destination(pos, step):
    end = pos + step
    while (end - 1) % SIZE + 1 in FORWARD:
        end += 3
    return (end - 1) % SIZE + 1, end > SIZE


def _pickup(tx, user, lap, pos, *, money=0, anitama=0):
    # 千万两格可能超出客户端钱包上限，沿用活动奖励转邮件的处理。
    for kind, amount in (("money", money), ("anitama", anitama)):
        if amount:
            credit(tx, user, kind, amount, uid=f"sugoroku-1-{lap}-{pos}-{kind}",
                   title="すごろくマス報酬", timestamp=datetime.fromtimestamp(server_clock.unix_seconds(), timezone.utc))


def _restore_bp(tx, user, pos):
    # Settle elapsed time first and leave any over-cap balance intact.
    from game import battles
    battles.spend(tx, user)
    stamina, anchor, bp, bp_anchor, *policy = tx.read(user)
    maximum = policy[2]
    if bp < maximum:
        bp = maximum if pos == BP_FULL else bp+1
        if bp == maximum:
            bp_anchor = server_clock.unix_seconds()
        tx.save(user, stamina, anchor, bp, bp_anchor, tuple(policy))


# MyPageSugorokuTop.CheckFriendExist (0x642FD4) 只检查停下时的首个同格好友。
# 使用看盘时的棋子位置。免费重掷会带回已结算的编号，不能按编号永久去重。
def _friend_step(tx, user, data, pos, left):
    if "friendStepItemIdList" not in data:
        raise LookupError("missing friend step list")
    ids = _list(data, "friend_steps", unique=False)
    if not ids:
        return 0
    cells = tx.snapshot(user, FRIEND_CELLS) or []
    current = not left and ROUTE[pos-1] in cells
    # The UID list is cleared after user_update, not after a free throw.
    previous = tx.value(user, "sugoroku.again_friend")
    if len(ids) > previous + int(current) or any(uid != FRIEND_STEP["uid"] for uid in ids):
        raise LookupError("invalid friend step")
    return FRIEND_STEP["num"] if current else 0


def handle(tx, user, action, data, catalog, area):
    if action != "sugoroku" and not action.endswith("_get_present") and number(data, "sugoroku_id") != 1:
        raise LookupError("unknown board")
    if action == "sugoroku_user_get_present":
        return claim_presents(tx, user, "sugoroku", data)
    if action == "sugoroku_user_add_present":
        return _board_present(tx, user, data)
    pos = tx.value(user, "sugoroku.pos", 1)
    laps = tx.value(user, "sugoroku.laps")
    dice = tx.value(user, DICE)
    step = dice or tx.value(user, "sugoroku.left")
    if action == "sugoroku_dice_throw_again":
        # MassKind 7 goes straight to CreateDiceThrowTask(true) (0x641FC8),
        # bypassing user_update. Validate and commit that landing here.
        if not tx.value(user, "sugoroku.again"):
            target, crossed = _destination(pos, step)
            if not step or crossed or target not in AGAIN:
                raise LookupError("no free roll")
            on_friend = ROUTE[target-1] in (tx.snapshot(user, FRIEND_CELLS) or [])
            if on_friend:
                _pickup(tx, user, laps, target, anitama=FRIEND_STEP["num"])
            counters.put(tx, user, "sugoroku.again_friend", int(on_friend))
            counters.put(tx, user, "sugoroku.pos", target)
            counters.put(tx, user, "sugoroku.left", 0)
            counters.put(tx, user, "sugoroku.again", 1)
            roll(tx, user, tx.snapshot(user, BONUSES))
        return {"dice_no_table": tx.snapshot(user, FACES)}
    if action == "sugoroku_user_update":
        # NetworkManager.retryNetRequest can resend this exact landing after
        # the die has been spent, including a partial move across the start.
        fields = ("sugoroku_id", "pos_id", "mass_id", "move_cnt", "add_lap_num")
        request = {key: number(data, key) for key in fields}
        new = ROUTE.index(request["pos_id"]) + 1
        request["friendStepItemIdList"] = data.get("friendStepItemIdList")
        previous = tx.snapshot(user, LANDING)
        if previous and previous["request"] == request:
            return previous["response"]
        destination, goal = _destination(pos, step)
        # 6.3.0 经过起点先结算圈奖，再走完剩余点数。一次最多九骰，可能跨两圈。
        left = pos + step - SIZE - 1 if goal else 0
        cell = _cell(new, tx.value(user, SEASON))
        if (not step or new in AGAIN or new != (1 if goal else destination) or request["move_cnt"] != left
                or request["add_lap_num"] != int(goal) or request["mass_id"] != cell["mass_id"]):
            raise LookupError("invalid landing")
        bonus = _friend_step(tx, user, data, new, left)
        coins = cell["item_num"] if cell["effect_id"] == 4 else 0
        if cell["effect_id"] == 6:
            if new == SEASON_POS:
                key = tx.value(user, SEASON)
            else:
                pots = tx.snapshot(user, POTS)
                if not pots or str(new - 1) not in pots:
                    raise LookupError("missing board prize")
                key = pots[str(new - 1)]
            items = gift_store.items(tx)
            _pot_cell(cell, key, catalog, items)
            if key == 0:
                coins = cell["item_num"]
            elif cell["effect_param1"] == 3 and key == 28:
                bonus += cell["item_num"]
            else:
                _grant_pot(tx, user, catalog, items, cell, laps, new)
        tx.store(user, FACES, None)
        if not left:
            tx.store(user, BONUSES, None)
            tx.store(user, POTS, None)
            counters.put(tx, user, SEASON, 0)
        counters.put(tx, user, DICE, 0)
        counters.put(tx, user, "sugoroku.left", left)
        counters.put(tx, user, "sugoroku.pos", new)
        counters.put(tx, user, "sugoroku.again", 0)
        counters.put(tx, user, "sugoroku.again_friend", 0)
        if cell["effect_id"] == 10:
            if new == SEASON_POS:
                _charm_gift(cell, gift_store.items(tx))
            tx.store(user, "sugoroku.gift", dict(em_item_type=cell["effect_param1"], em_id=cell["effect_param2"],
                                                em_num=cell["item_num"], em_level=0, em_awake=0,
                                                name=cell["item_name"], icon=cell["icon_id"]))
        if coins or bonus:
            _pickup(tx, user, laps + int(goal), new, money=coins, anitama=bonus)
        if new in (BP_ONE, BP_FULL):
            _restore_bp(tx, user, new)
        name = ""
        if goal:
            laps = counters.add(tx, user, "sugoroku.laps", 1)
            name, money, key, amount = _lap_prize(tx, laps)
            mail_prize(tx, user, f"sugoroku-1-{laps}", "すごろく周回報酬", f"{laps}周目達成の報酬\n{name}",
                       money, item_id=key, item_num=amount)
        response = dict(lap_num=laps, is_goal_reward=goal, goal_reward_name=name)
        tx.store(user, LANDING, dict(request=request, response=response))
        return response
    if action != "sugoroku":
        raise LookupError("invalid board action")
    counters.put(tx, user, "sugoroku.joined", 1)
    identity = player(tx, user, catalog)
    identity.update(pos_id=ROUTE[pos-1], dice_throw_flag=bool(dice), lap_num=laps, move_cnt=tx.value(user, "sugoroku.left"))
    board = social(tx, user, "sugoroku", catalog, "sugoroku.")
    cells = sorted({friend["pos_id"] for friend in board["sugoroku_friend"]})
    tx.store(user, FRIEND_CELLS, cells or None)
    if cells:
        # MyPageSugorokuTop (0x641954) indexes the array before displaying the name.
        board["friend_step_param"] = [FRIEND_STEP]
    return dict(board,
                sugoroku_id=1, end_time=server_clock.week_end(), area_id=[area],
                dice_no_table=tx.snapshot(user, FACES) if dice else [], start_pos_id=ROUTE[0],
                yoko_mass_max=WIDTH, tate_mass_max=HEIGHT,
                # 6.3.0 drawInit 每行向左偏移 20，格距 94。背景保留一像素余量。
                map_move_rate_x=227 / (94 * (WIDTH - 1)),
                map_move_rate_y=0.1, map_move_end_left=0.0, map_move_end_right=0.0,
                map_move_end_up=0.0, map_move_end_down=0.0, sugoroku_player=identity,
                map_param=_map(tx, user, catalog, bool(step)), is_outside_period=False,
                is_goal_reward=True, goal_reward_name=_lap_prize(tx, laps+1)[0])
