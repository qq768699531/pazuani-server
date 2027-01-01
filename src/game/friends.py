"""Friend views and ordinary battle support."""

import secrets

from database import core
from database.activities import Activities
from database.friends import Friends
import database.friends
from game import (
    character_inventory, commander_state, counters, draw_pools, numeric_rules, player, preferences, puzzle_rules,
    server_clock, shop_limits,
)
from game.domain.numeric_rules import validate_display_name


FRIEND_POINTS = 10
WANDERER_POINTS = 5
# 早期三名流浪人见 https://apk.tw/thread-123515-1-1.html 。刷新反馈见 V63000_PLAYER_FEEDBACK.md G04。
WANDERER_SLOTS = 3
POINT_INTERVAL = 3600
NO_HELPER = -1  # MyPageResultFriendRequest 0x5F7804 skips the friend lookup for negative IDs.


def _name(tx, user):
    settings = tx.home_settings(user)
    if not settings or not settings[0]:
        raise LookupError("missing player home name")
    validate_display_name(settings[0])
    return settings[0]


def my_friends(db, user):
    records = database.friends.my_friend_data(db, user)
    if not records:
        raise LookupError("missing player home settings")
    name = records[0][0]
    validate_display_name(name)
    rows = []
    for _, other, number, *values in records:
        if other is None:  # The outer join preserves the caller with no friends.
            continue
        if type(number) is not int or not 0 < number < 2**31:
            raise LookupError("missing or invalid public friend ID")
        values = preferences.with_defaults(values)
        if any(type(value) is not int or not -(2**31) <= value < 2**31 for value in values):
            raise ValueError("invalid friend preferences")
        rows.append({"id": number, **dict(zip(preferences.REMOTE_FIELDS, values, strict=True))})
    return {"userName": name, "friendList": rows}


def limits(tx, user, rules):
    level = commander_state.position(tx, user, rules).level

    values = commander_state.limits(level, rules)
    return level, values["pl_maxcost"], values["pl_maxfriend"]


def _summary(tx, user, rules, friend_id):
    level, cost, capacity = limits(tx, user, rules)
    return {"friend_id": friend_id, "name": _name(tx, user), "lv": level,
            "last_login": tx.value(user, "login.last"), "pl_maxcost": cost,
            "num_friend": len(tx.friends(user)), "max_friend": capacity}


def _party(db, key, catalog):
    return party_from_equipment(character_inventory.equip_data(db, key, catalog))


def _selected_slots(data):
    if not data:
        raise LookupError("missing friend formation")
    equip = data["equipData"]
    team = next(t for t in equip["tbl_list"] if t["tbl_id"] == equip["equip_tbl_id"])
    return team["charaList"]


def party_from_equipment(data):
    return [unit for unit in _selected_slots(data) if unit["char_id"] != -1]


def helper_leader(inventory, helper, catalog):
    """Only the unit lent as slot 5 in battle_compo participates in battle."""
    party = party_from_equipment(character_inventory.equip_data_in_transaction(inventory, helper, catalog))
    if not party:
        raise LookupError("helper formation empty")
    return party[0]


def helper_skills(tx, account, catalog):
    """Read the current leader of a validated helper in the battle transaction."""
    if account is None:
        return ()
    return helper_leader(tx, account, catalog)["skill"]


def battle_rates(tx, user, catalog, support):
    skills = helper_skills(tx, (support or {}).get("account"), catalog)
    return puzzle_rules.reward_rates(tx, user, catalog, ally_skills=skills)


def _helper_number():
    # Eight digits keep non-player aliases outside the entire SDK sequence.
    return 10_000_000 + secrets.randbelow(90_000_000)


def public_id(tx, user, *, preview=False):
    row = tx.stored_number(user)
    if row:
        return row[0]
    # 两名陌生人同时刷新时各自已锁住自己的存档。列表沿用只读快照，出战再验证。
    if not (tx.read_only() if preview else tx).save_exists(user):
        raise LookupError("missing player")
    # Player numbers are authoritative across SDK, search, battles and ranking.
    candidate = int(user) if user.isascii() and user.isdecimal() and len(user) <= 10 else 0
    numeric = 0 < candidate < 2**31 and str(candidate) == user
    while True:
        if not numeric:
            candidate = _helper_number()
            if tx.save_exists(str(candidate)):
                continue
        if tx.reserve_number(user, candidate):
            return candidate
        # The initial snapshot can predate another registration of this
        # player. Read the winning row only after the unique key conflict.
        current = tx.stored_number(user, lock=True)
        if current and (not numeric or current[0] == candidate):
            return current[0]
        if numeric:
            raise LookupError("player number already assigned")


def account(tx, number):
    # Don't take a gap lock on the unique index before inserting a new
    # mapping. Revalidate existing aliases with a current read.
    reader = tx.read_only()
    if reader.registered_account(number) is not None:
        return tx.registered_account(number)
    user = str(number)
    if tx.save_exists(user) and public_id(tx, user) == number:
        return user
    return None


def change_friendship(tx, user, other, action, now):
    pair = sorted((user, other))
    if action == "friend_pending_delete":
        tx.cancel(user, other)
    elif action == "delete_friend":
        tx.remove_pair(*pair)
        tx.cancel(other, user)
    elif other in tx.friends(user):
        return True
    elif action == "request_friend":
        if other in tx.incoming(user):
            return False
        tx.request(user, other)
    elif action == "approval_friend":
        if not tx.cancel(other, user):
            return False
        tx.cancel(user, other)
        # Allocate both public IDs in the same transaction as acceptance.
        for member in pair:
            public_id(tx, member)
        tx.insert_pair(*pair, now)
    else:
        raise ValueError("unknown friendship operation")
    return True


def record_invitations(tx, user, ids):
    day = server_clock.unix_seconds() // 86400
    # INetReqAddInviteMobatomoList reports the SDK selection. No outbound messages.
    log = tx.snapshot(user, "mobage.invites")
    previous = log["ids"] if log and log["day"] == day else []
    selected = sorted(set(previous).union(ids))
    if len(selected) > 100:
        raise LookupError("daily invite limit")
    if selected != previous:
        tx.store(user, "mobage.invites", dict(day=day, ids=selected))
    return len(selected)


def lock_participants(tx, user, public_id):
    """Lock both saves in account order before checking eligibility or reading equipment."""
    accounts = {user}
    if type(public_id) is int and 0 < public_id < 2**31:
        reader = tx.read_only()
        other = reader.registered_account(public_id)
        if other:
            accounts.add(other)
    if not all(tx.save_exists(account) for account in sorted(accounts)):
        raise LookupError("save unavailable")


def is_helper(tx, user, other, *, previously_selected=False):
    if other is None or other == user:
        return False
    if other in tx.friends(user) or other in tx.builtin_helpers():
        return True
    view = tx.read_only()
    shown = previously_selected or other in (view.snapshot(user, "support.wanderers") or ())
    return shown and view.available_wanderer(other)


def _support_status(tx, user, helper, linked, now, *, listed=False):
    maximum = FRIEND_POINTS if linked else WANDERER_POINTS
    last = tx.value(user, f"help.{helper}", -1)
    if listed:
        # 066 echoes the points displayed before selecting a helper. A recovery
        # tick during selection must not invalidate the signed callback.
        shown = tx.value(user, "support.listed", now)
        if last < shown <= now:
            now = shown
    elapsed = maximum * POINT_INTERVAL if last < 0 else max(0, now - last)
    return min(maximum, elapsed // POINT_INTERVAL), max(0, maximum * POINT_INTERVAL - elapsed)


def support_offer(tx, user, helper, *, previously_selected=False):
    if helper == NO_HELPER:
        return dict(tgtId=NO_HELPER, isFriend=True, point=0)
    if helper <= 0:
        return None
    other = tx.registered_account(helper)
    if not is_helper(tx, user, other, previously_selected=previously_selected):
        raise LookupError("unavailable helper")
    linked = other in tx.friends(user)
    points, _ = _support_status(tx, user, helper, linked, server_clock.unix_seconds(), listed=True)
    return dict(account=other, tgtId=helper, isFriend=linked, point=points)


def record_support(tx, user, offer):
    tx.store(user, "support.battle", offer)


# 战果页可能在无助战、零点数时仍发确认。按本场借用记录核对，不能拿新候选覆盖旧场次。
def support_bonus(db, user, payload):
    if (any(type(payload.get(field)) is not int for field in ("myId", "tgtId", "point"))
            or type(payload.get("isFriend")) is not bool or str(payload["myId"]) != user
            or not 0 < payload["myId"] < 2**31
            or (payload["tgtId"] != NO_HELPER and not 0 < payload["tgtId"] < 2**31)):
        raise LookupError("invalid support request")
    with core.transaction(db, Activities) as tx:
        if payload["point"] == 0:
            # MyPageResultFriendRequest 0x5F7470 echoes the selected row
            # before checking the helper again. Zero confirms only the
            # borrower's receipt, with no lender balance or cooldown to lock.
            if not tx.save_exists(user):
                raise LookupError("missing player")
            offer = tx.snapshot(user, "support.battle")
            if not offer or any(payload[k] != offer[k] for k in ("tgtId", "isFriend", "point")):
                raise LookupError("no matching zero-point confirmation")
            tx.store(user, "support.battle", None)
            return dict(friend_p_add=0, friend_p_new=tx.value(user, "friend"),
                        friend_p_max=shop_limits.FRIEND_POINT_LIMIT)
        # Read the account first without taking the public-ID lock ahead of a player lock.
        reader = tx.read_only()
        other = reader.registered_account(payload["tgtId"])
        if not other or other == user or not all(tx.save_exists(k) for k in sorted((user, other))):
            raise LookupError("unavailable helper")
        offer = tx.snapshot(user, "support.battle")
        if (not offer or offer.get("account") != other
                or any(payload[field] != offer[field] for field in ("tgtId", "isFriend"))
                or payload["point"] not in (offer["point"], offer.get("quest_display_point"))
                or tx.registered_account(payload["tgtId"]) != other
                or (other in tx.friends(user)) != offer["isFriend"]
                or not is_helper(tx, user, other, previously_selected=True)):
            raise LookupError("no matching support settlement")
        tx.store(user, "support.battle", None)
        timestamp = server_clock.unix_seconds()
        # Another paid run can already have a sequence when the old callback arrives.
        available, _ = _support_status(tx, user, offer["tgtId"], offer["isFriend"], timestamp)
        amount = min(offer["point"], available)
        if amount:
            counters.put(tx, user, f"help.{offer['tgtId']}", timestamp)
        limit = shop_limits.FRIEND_POINT_LIMIT
        before = tx.value(user, "friend")
        now = counters.add(tx, user, "friend", amount, limit)
        held = tx.value(other, "friend")
        credited = counters.add(tx, other, "friend", amount, limit) - held
        if credited:
            batch = tx.value(other, "support.batch")
            seen = f"support.seen.{payload['myId']}"
            if tx.value(other, seen, -1) != batch:
                counters.put(tx, other, seen, batch)
                counters.add(tx, other, "helpers" if offer["isFriend"] else "wanderers", 1)
            counters.add(tx, other, "support_pending", credited)
        return dict(friend_p_add=now-before, friend_p_new=now, friend_p_max=limit)


# 借出者重读的是已入账通知。断开连接或再次进入首页都不能再发一次。
def support_notice(db, user):
    with core.transaction(db, Activities) as tx:
        if player.supported_in_transaction(tx, user) is None:
            return None
        balance = tx.value(user, "friend")
        data = dict(friendNum=tx.value(user, "helpers"), wandererNum=tx.value(user, "wanderers"),
                    getPoint=tx.value(user, "support_pending"), nowPoint=balance,
                    gachaPoint=max(0, draw_pools.draw_cost(tx, "friend").amount - balance))
        if data["getPoint"]:
            for key in ("helpers", "wanderers", "support_pending"):
                counters.put(tx, user, key, 0)
            counters.add(tx, user, "support.batch", 1)
        return data


def _friend_keys(tx, user, linked, action):
    if action == "friend_pending":
        keys = tx.outgoing(user)
    else:
        keys = list(linked)
        if action == "stock_friend":
            keys.extend(tx.incoming(user))
    return keys


def _change_friendship(db, tx, user, other, action, linked, rules, full):
    if action == "request_friend":
        # MyPageFriendRequestTask: full means the recipient, result 1 the
        # sender, result 3 an existing invitation (message 913).
        reminder = preferences.get(db, other)["rem_friend"]
        if other not in linked:
            outgoing = user in tx.incoming(other)
            if outgoing or other in tx.incoming(user):
                return dict(result=3, status=outgoing, full=False, rem_friend=reminder)
    at_limit = full or len(linked) >= _summary(tx, user, rules, public_id(tx, user))["max_friend"]
    ok = other in linked or (not at_limit and change_friendship(tx, user, other, action, server_clock.unix_seconds()))
    result = {"result": 0 if ok else 1, "status": ok, "full": full}
    if action == "request_friend":
        result["rem_friend"] = reminder
    return result


def _helper_leaders(tx, user, linked, catalog, assets):
    # MyPageQuestHelper.loadStart caches every displayed avatar before selection.
    # Selection is a preview. Locking another save here would invert the
    # account order used by support_bonus and reciprocal list refreshes.
    leaders = {}

    def add(key):
        unit = helper_leader(tx, key, catalog)
        if assets is None or assets.avatar_available(character_inventory.display_model(unit)):
            leaders[key] = unit

    for key in linked:
        add(key)
    guests = []
    for key in tx.wanderers(user, linked):
        add(key)
        if key in leaders:
            guests.append(key)
            if len(guests) == WANDERER_SLOTS:
                break
    # 没有可借真人时保留原有五属性支援。真人不足时只补足空位。
    if len(guests) < WANDERER_SLOTS:
        before = len(leaders)
        for key in tx.builtin_helpers():
            if key != user and key not in leaders:
                add(key)
            if guests and len(leaders) - before == WANDERER_SLOTS - len(guests):
                break
    keys = list(leaders)
    if not leaders:
        unit = helper_leader(tx, user, catalog)
        if assets is not None and not assets.avatar_available(character_inventory.display_model(unit)):
            raise LookupError("no published helper avatar")
        leaders[user] = unit
    return leaders, keys, guests


def handle(db, user, action, payload, catalog, *, assets=None):
    if action == "battle_friend_list" and type(payload.get("big_boss")) is not bool:
        raise ValueError("big_boss must be boolean")
    if action == "invite_code":
        with core.transaction(db, Friends) as tx:
            return {"user_id": public_id(tx, user)}
    rules = numeric_rules.load_commander_progression(db)
    with core.transaction(db, Activities) as tx:
        now = server_clock.unix_seconds()
        if action in ("stock_friend", "battle_friend_list", "friend_pending"):
            view = tx
            if action == "battle_friend_list":
                # 存档行串行化同一玩家的展示时间写入。预览用快照，避免锁住尚不存在的冷却记录。
                if not tx.save_exists(user):
                    raise LookupError("missing player")
                view = tx.read_only()
            linked = view.friends(user)
            if action == "battle_friend_list":
                leaders, keys, guests = _helper_leaders(view, user, linked, catalog, assets)
                previous = view.snapshot(user, "support.wanderers")
                # 已锁定本人存档。首次写入不要先删除空范围，避免双方互刷时的间隙锁死锁。
                if guests and previous is None:
                    tx.insert_snapshot(user, "support.wanderers", guests)
                elif guests != (previous or []):
                    tx.store(user, "support.wanderers", guests or None)
            else:
                keys = _friend_keys(view, user, linked, action)
            numbers = {key: public_id(tx, key, preview=action == "battle_friend_list") for key in sorted(keys)}
            rows = [(key, _summary(view, key, rules, numbers[key])) for key in keys]
            offers = {row["friend_id"]: _support_status(view, user, row["friend_id"], key in linked, now)
                      for key, row in rows if key in linked or action == "battle_friend_list"}
            if action == "battle_friend_list":
                if offers and not payload["big_boss"]:
                    counters.put(tx, user, "support.listed", now)
                if not offers:
                    # The selection and result screens both require a real leader to render.
                    # Only a positive friend_id lends that unit (MyPageBattle 0x5B7510).
                    level, cost, capacity = limits(tx, user, rules)
                    rows = [(user, dict(friend_id=NO_HELPER, name="助っ人無し", lv=level,
                                        last_login=tx.value(user, "login.last"), pl_maxcost=cost,
                                        num_friend=0, max_friend=capacity))]
                    offers[NO_HELPER] = (0, 0)
        else:
            field = {"friend_pending_delete": "friend_id", "teaminfo": "tgt_user_id"}.get(action, "tgt_id")
            target = payload.get(field)
            # MyPageFriendSearchID parses all-zero digits as 0 (0x56B688).
            minimum = 0 if action == "check_friend" else 1
            if type(target) is not int or not minimum <= target < 2**31:
                raise ValueError("invalid friend ID")
            changing = action in ("approval_friend", "request_friend", "delete_friend", "friend_pending_delete")
            if changing:
                # As in support_bonus, take both save locks in the same order
                # before locking a target ID or checking either player's capacity.
                reader = tx.read_only()
                candidate = reader.registered_account(target) or str(target)
                if candidate == user:
                    raise LookupError("friend unavailable")
                present = {k for k in sorted((user, candidate)) if tx.save_exists(k)}
                if user not in present:
                    raise LookupError("friend unavailable")
                if action in ("delete_friend", "friend_pending_delete"):
                    # Both 6.3.0 delete callbacks refresh the list. Apply the
                    # pair-specific removal even if account deletion got there
                    # first, without loading a profile or assigning a new ID.
                    if tx.registered_account(target) not in (None, candidate):
                        raise LookupError("friend unavailable")
                    change_friendship(tx, user, candidate, action, server_clock.unix_seconds())
                    return {}
                if candidate not in present:
                    # Account deletion removes invitations. MyPageFriendApproval
                    # 0x5678C8 reads result 1 as withdrawn when full is false.
                    if action == "approval_friend":
                        return dict(result=1, status=False, full=False)
                    raise LookupError("friend unavailable")
            other = account(tx, target) if target else None
            if not other or (other == user and action != "teaminfo") or (changing and other != candidate):
                # 0x56B290 checks for a missing response before accessing equip.
                # A nonzero header id instead takes the generic title error path.
                if action == "check_friend":
                    return None
                raise LookupError("friend unavailable")
            summary = _summary(tx, other, rules, public_id(tx, other))
            if action == "teaminfo":
                metric = f"raid_points.{now // 604800}"
                score = tx.value(other, metric)
                rank = counters.rank(tx, metric, score)
            full = summary["num_friend"] >= summary["max_friend"]
            if changing:
                return _change_friendship(db, tx, user, other, action, tx.friends(user), rules, full)
            rows = [(other, summary)]

    friends, requests, pending = [], [], []
    for key, row in rows:
        if action == "teaminfo":
            # MyPageRaidUIBushou (0x637A4C, 0x637E8C) requires the -1 entries
            # to disable long taps and hide level and cost in each vacant slot.
            party = _selected_slots(character_inventory.equip_data(db, key, catalog))
        else:
            party = [leaders[key]] if action == "battle_friend_list" else _party(db, key, catalog)
        if not party or party[0]["char_id"] == -1:
            raise LookupError("missing leader")
        if action == "teaminfo":
            return {"user_id": row["friend_id"], "name": row["name"], "rank": rank,
                    "point": score, "equip_array": party, "noEntry": False, "failure": False}
        if action == "check_friend":
            return {"lv": row["lv"], "last_login": row["last_login"], "equip": party[0], "name": row["name"],
                    "full": full, "friend_num": row["num_friend"], "friend_max": row["max_friend"]}
        if action == "friend_pending":
            pending.append({**{k: row[k] for k in ("friend_id", "name", "lv", "last_login")},
                            "leader": party[0]})
            continue
        del row["lv"]
        row.update(approval=int(key in linked), entry_date=linked.get(key, 0), equip=party[0],
                   rem_friend=preferences.get(db, key)["rem_friend"])
        (friends if key in linked else requests).append(row)
    if action == "friend_pending":
        return {"pending_list": pending}
    if action == "battle_friend_list":
        candidates = []
        for row in friends + requests:
            points, timer = (0, 0) if payload["big_boss"] else offers[row["friend_id"]]
            # MyPageResultFriendRequest 0x5F78C0 offers a friend request for
            # wanderers, even the negative solo ID. 066 sends !wanderer.
            wanderer = row["friend_id"] != NO_HELPER and not row["approval"]
            candidates.append(dict(param=row, point=points, use_timer=timer, wanderer=wanderer,
                                   useCount=int(timer > 0)))
        return {"drawList": candidates}
    used = [number for number, (_, timer) in offers.items() if timer]
    return {"friends": friends, "friend_req": requests, "friendUseList": used}
