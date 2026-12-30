"""Signed v63000 board rolls and friend presents. See docs/BOARD_EVENTS.md."""

import json
import secrets
from datetime import datetime, timezone

from database import activities, gift_store
from database.core import snapshot_reader
from database.character import CharacterInventoryTransaction
from database.mail import MailTransaction
from game import battles, character_inventory, friends, numeric_rules, server_clock, wallet

COINS = {3: 20, 5: 40, 7: 60}
GIFT = 20
SIZE = 8
DIE_SIDES = 6
AGAIN = 4
PRESENT = 6
BP_ONE, BP_FULL = 2, 8
DICE = "sugoroku.die"
LANDING = "sugoroku.landing"
FRIEND_CELLS = "sugoroku.friend_cells"
FRIEND_STEP = dict(uid=1, num=20, name="20両", isAnitama=False, isMoney=True)
# 71st Sugoroku player log, October 2024. See docs/BOARD_EVENTS.md.
KEY_LAPS = {2: 25, 5: 26, 20: 26, 40: 27, 55: 27}
LAP_MONEY = 100


def mail_prize(tx, user, uid, title, body, amount, *, item_id=None):
    # v63000 mypage_msg 892–893 and 960–961 distinguish mail prizes from instant pickups.
    now = datetime.fromtimestamp(server_clock.unix_seconds(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    mailbox = MailTransaction(tx.definition_connection())
    mailbox.deliver_mail(user, uid, title, body, now, 0, amount, 0, item_id=item_id, item_num=int(item_id is not None))


def _lap_prize(tx, lap):
    key = KEY_LAPS.get(lap)
    if key is None:
        return f"{LAP_MONEY}両", LAP_MONEY, None
    item = gift_store.items(tx.definition_connection()).get(key)
    if not item or item[0] != key or not item[1].strip():
        raise LookupError("missing lap key definition")
    return f"{item[1]}×1", 0, key


def number(data, key, default=None):
    value = data.get(key, default)
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("invalid " + key)
    return value


def _list(data, key, *, unique=True):
    # INetReq...GetPresent and INetReqSugorokuUserUpdate write JSON strings.
    try:
        values = json.loads(data[key])
    except (TypeError, ValueError, RecursionError) as exc:
        raise LookupError("invalid present list") from exc
    if (not isinstance(values, list) or len(values) > 100
            or any(type(i) is not int or not 0 < i < 2**31 for i in values)
            or (unique and len(set(values)) != len(values))):
        raise LookupError("invalid present IDs")
    return values


def _box(tx, user, mode):
    # Both 6.3.0 gift lists render name verbatim for money (0x6827D0, 0x6900E4).
    items = []
    for uid, name, self_sent in tx.inbox(user, mode):
        item = dict(uid=uid, name=f"{GIFT}両", num=GIFT, friend_name=name, icon_id=4,
                    isMoney=True, received_flag=False)
        if mode == "quest":
            # 0x682838 switches between a chest and the sender's name.
            item["is_from_tresure_box"] = bool(self_sent)
        items.append(item)
    return {mode + "_present": items, mode + "_present_num": len(items)}


def claim_presents(tx, user, mode, data):
    ids = _list(data, "uid_list")
    for uid in ids:
        tx.claim(user, mode, uid)
    if ids:
        wallet.change(tx, user, money=GIFT * len(ids))
    return _box(tx, user, mode)


def _deliver(tx, user, target, mode, key):
    full = len(tx.inbox(target, mode)) >= 100
    sent = not full and tx.send(user, target, mode, key, friends._name(tx, user))
    return full, sent


def quest_present(tx, user, data, prefix, uid):
    # MyPageQuestPresentForFriendTask: optional friend, then self, then movement.
    receiver = number(data, "send_user_id")
    if receiver == tx.public_id(user):
        # Self and friend have disjoint sender/recipient pairs. For self the
        # uniqueness key is the campaign-wide chest UID, independent of day.
        full, sent = _deliver(tx, user, user, "quest", uid)
    else:
        target = tx.registered_account(receiver)
        if target not in tx.friends(user):
            raise LookupError("not a friend")
        receipt = prefix + "gift." + str(uid)
        if tx.value(user, receipt):
            full, sent = False, False
        else:
            full, sent = _deliver(tx, user, target, "quest", server_clock.unix_seconds() // 86400)
            if sent:
                tx.put(user, receipt, 1)
    return dict(_box(tx, user, "quest"), is_stock_max=full, is_not_add=not sent)


def _board_present(tx, user, data):
    grant = tx.snapshot(user, "sugoroku.gift")
    if not grant or any(type(data.get(k)) is not int or data[k] != v for k, v in grant.items()):
        raise LookupError("invalid board gift")
    target = tx.registered_account(number(data, "friend_id"))
    if target == user or target not in tx.friends(user):
        raise LookupError("not a friend")
    full, _ = _deliver(tx, user, target, "sugoroku", server_clock.unix_seconds() // 86400)
    if not full:
        tx.store(user, "sugoroku.gift", None)
    return dict(is_stock_max=full)


def player(tx, user, catalog):
    inventory = CharacterInventoryTransaction(tx.definition_connection())
    party = friends.party_from_equipment(character_inventory.equip_data_in_transaction(inventory, user, catalog))
    if not party:
        raise LookupError("empty party")
    unit = party[0]
    return dict(model_id=character_inventory.display_model(unit), attribute=unit["param"]["em_attribute"],
                user_name=friends._name(tx, user), equip=unit)


def social(transaction, user, mode, catalog, prefix):
    # Both friends may already hold their own save locks. Read the display
    # data without locking the other save. Claims still use the writer.
    tx = activities.Activities(snapshot_reader(transaction.definition_connection()))
    others = []
    rules = numeric_rules.load_commander_progression(tx.definition_connection())
    for friend in tx.friends(user):
        if not tx.value(friend, prefix + "joined"):
            continue
        other = player(tx, friend, catalog)
        other.update(user_id=tx.public_id(friend), isStockMax=len(tx.inbox(friend, mode)) >= 100,
                     last_login=tx.value(friend, "login.last"), pl_maxcost=friends.limits(tx, friend, rules)[1])
        if mode == "quest":
            for field in ("pos_id_x", "pos_id_y", "search_point"):
                other[field] = tx.value(friend, prefix + field)
        else:
            other.update(pos_id=tx.value(friend, "sugoroku.pos", 1), lap_num=tx.value(friend, "sugoroku.laps"))
        others.append(other)
    return {**_box(transaction, user, mode), mode+"_friend": others, "friend_step_param": []}


def roll(tx, user):
    # GetPlayerMoveNum sums the complete array, so a single die is a single value.
    tx.store(user, LANDING, None)
    tx.put(user, DICE, secrets.randbelow(DIE_SIDES)+1)


def _cell(pos):
    effect = {1: 1, AGAIN: 7, PRESENT: 10, BP_ONE: 8, BP_FULL: 9}.get(pos, 4 if pos in COINS else 0)
    money = GIFT if pos == PRESENT else COINS.get(pos, 0)
    return dict(index=pos-1, pos_id=pos, mass_id=effect, effect_id=effect,
                effect_param1=1 if pos == BP_ONE else COINS.get(pos, 0), effect_param2=0,
                effect_param3=money if pos == PRESENT else 0, effect_param4=0, effect_param5=0,
                item_num=money, icon_id=4 if money else 0,
                item_name=f"{money}両" if pos == PRESENT else "両" if money else "", item_txt="")


def _restore_bp(tx, user, pos):
    # Settle elapsed time first and leave any over-cap balance intact.
    battles.spend(tx, user)
    stamina, anchor, bp, bp_anchor, *policy = tx.read(user)
    maximum = policy[2]
    if bp < maximum:
        bp = maximum if pos == BP_FULL else bp+1
        if bp == maximum:
            bp_anchor = server_clock.unix_seconds()
        tx.save(user, stamina, anchor, bp, bp_anchor, tuple(policy))


def _friend_step(tx, user, data, pos, left):
    # CheckFriendExist stops at the first active piece on the final square.
    # Use the positions sent to this player, even if a friend has since moved.
    if "friendStepItemIdList" not in data:
        raise LookupError("missing friend step list")
    ids = _list(data, "friendStepItemIdList", unique=False)
    if not ids:
        return 0
    cells = tx.snapshot(user, FRIEND_CELLS) or []
    current = not left and pos in cells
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
            if not step or pos + step != AGAIN:
                raise LookupError("no free roll")
            on_friend = AGAIN in (tx.snapshot(user, FRIEND_CELLS) or [])
            if on_friend:
                wallet.change(tx, user, money=FRIEND_STEP["num"])
            tx.put(user, "sugoroku.again_friend", int(on_friend))
            tx.put(user, "sugoroku.pos", AGAIN)
            tx.put(user, "sugoroku.left", 0)
            tx.put(user, "sugoroku.again", 1)
            roll(tx, user)
        return {"dice_no_table": [tx.value(user, DICE)]}
    if action == "sugoroku_user_update":
        # NetworkManager.retryNetRequest can resend this exact landing after
        # the die has been spent, including a partial move across the start.
        fields = ("sugoroku_id", "pos_id", "mass_id", "move_cnt", "add_lap_num")
        request = {key: number(data, key) for key in fields}
        new = request["pos_id"]
        request["friendStepItemIdList"] = data.get("friendStepItemIdList")
        previous = tx.snapshot(user, LANDING)
        if previous and previous["request"] == request:
            return previous["response"]
        goal = pos + step > SIZE
        destination = (pos + step - 1) % SIZE + 1
        # Some clients report the start square separately before using remaining steps.
        left = destination - 1 if goal and new == 1 else 0
        if (not step or new == AGAIN or new != destination - left or request["move_cnt"] != left
                or request["add_lap_num"] != int(goal) or request["mass_id"] != _cell(new)["mass_id"]):
            raise LookupError("invalid landing")
        coins = COINS.get(new, 0) + _friend_step(tx, user, data, new, left)
        tx.put(user, DICE, 0)
        tx.put(user, "sugoroku.left", left)
        tx.put(user, "sugoroku.pos", new)
        tx.put(user, "sugoroku.again", 0)
        tx.put(user, "sugoroku.again_friend", 0)
        if new == PRESENT:
            tx.store(user, "sugoroku.gift", dict(em_item_type=0, em_id=0, em_num=GIFT, em_level=0, em_awake=0))
        if coins:
            wallet.change(tx, user, money=coins)
        if new in (BP_ONE, BP_FULL):
            _restore_bp(tx, user, new)
        name = ""
        if goal:
            laps = tx.add(user, "sugoroku.laps", 1)
            name, money, key = _lap_prize(tx, laps)
            mail_prize(tx, user, f"sugoroku-1-{laps}", "すごろく周回報酬", f"{laps}周目達成の報酬\n{name}",
                       money, item_id=key)
        response = dict(lap_num=laps, is_goal_reward=goal, goal_reward_name=name)
        tx.store(user, LANDING, dict(request=request, response=response))
        return response
    if action != "sugoroku":
        raise LookupError("invalid board action")
    tx.put(user, "sugoroku.joined", 1)
    identity = player(tx, user, catalog)
    identity.update(pos_id=pos, dice_throw_flag=bool(dice), lap_num=laps, move_cnt=tx.value(user, "sugoroku.left"))
    board = social(tx, user, "sugoroku", catalog, "sugoroku.")
    cells = sorted({friend["pos_id"] for friend in board["sugoroku_friend"]})
    tx.store(user, FRIEND_CELLS, cells or None)
    if cells:
        # MyPageSugorokuTop (0x641954) indexes the array before displaying the name.
        board["friend_step_param"] = [FRIEND_STEP]
    return dict(board,
                sugoroku_id=1, end_time=server_clock.week_end(), area_id=[area],
                dice_no_table=[dice] if dice else [], start_pos_id=1, yoko_mass_max=SIZE, tate_mass_max=1,
                # UI_sugoroku: use the right overhang minus one UI unit for
                # rounding across the full row (6.3.0 drawInit, UpdateBG).
                map_move_rate_x=((1088 - 640) / 2 + 4 - 1) / (94 * (SIZE - 1)),
                map_move_rate_y=1.0, map_move_end_left=0.0, map_move_end_right=0.0,
                map_move_end_up=0.0, map_move_end_down=0.0, sugoroku_player=identity,
                map_param=[_cell(p) for p in range(1, SIZE+1)], is_outside_period=False,
                is_goal_reward=False, goal_reward_name=_lap_prize(tx, laps+1)[0])
