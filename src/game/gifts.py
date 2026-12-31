"""v63000 automatic gift grants."""
# INetReqGiftParamList 返回礼包列表，资格与领取凭据独立于按月签到。
# 首页并发打开时，记录领取与写入库存须一起提交。
# [资料来源](../../docs/SOURCES.md#赠礼与抽取)
from uuid import uuid4
from datetime import datetime, timezone
from threading import Lock

from database import core
from database import gift_store as store
from database.activities import Activities
from game import automatic_rewards, character_collection, character_inventory, counters, server_clock, shop_limits
from game.domain.numeric_rules import MAX_CLIENT_INT, is_client_int


# A first claim can lock the same empty inventory and progress ranges for
# different users. Queue only 005 before taking a connection, not grant()
# itself, which also runs inside battle and mail transactions.
_claim_gate = Lock()


class Conflict(Exception):
    pass


def login(tx, user, now):
    day = now // 86400
    previous = tx.value(user, "gift.login", -1)
    if previous >= day:
        return
    counters.put(tx, user, "gift.login", day)
    if previous >= 0:
        for campaign in store.campaigns_by_absence(tx, "return", now, day - previous):
            key = "gift.earned." + campaign
            counters.put(tx, user, key, tx.value(user, key) + 1)


def validate_character_level(level, maximum):
    if not 1 <= level <= maximum:
        raise ValueError(f"武将奖励等级 {level} 超出范围 1–{maximum}")


def valid_collection_number(number):
    return number > 0


def check_scheduled_rewards(reader, character, now, *, maximum=None, collection_no=None):
    for campaign, ordinal, level in store.scheduled_rewards(reader, "character", character, now):
        try:
            if collection_no is not None and not valid_collection_number(collection_no):
                raise ValueError("礼包武将需要正数图鉴号")
            if maximum is not None:
                validate_character_level(level, maximum)
        except ValueError as error:
            raise ValueError(f"活动 {campaign} 第 {ordinal + 1} 项武将 {character}，{error}") from error


def material_conflicts(held, configured):
    return [field for field, old, new in zip(store.MATERIAL[1:], held, configured, strict=True) if old != new]


def _check_materials(conn, definitions):
    if not definitions:
        return
    proposed = {row["id"]: tuple(row[k] for k in store.MATERIAL[1:]) for row in definitions}
    for key, *held in store.held_materials(conn):
        if key in proposed:
            conflicts = material_conflicts(held, proposed[key])
            if conflicts:
                raise ValueError(f"进化素材 {key} 与玩家库存冲突，字段 {', '.join(conflicts)}")


def _publish(conn, rows, definitions, now):
    _check_materials(conn, definitions)
    existing = {row["id"]: row for row in store.campaigns(conn)}
    for row in rows:
        key = row["id"]
        if not key:
            row["id"] = uuid4().hex
            continue
        old = existing.pop(key, None)
        if old is None or old["kind"] != row["kind"]:
            raise ValueError("活动编号重复、失效或更改了礼包类型")
        # Only a return campaign reopened after expiry starts a new earning period.
        if old["kind"] == "return" and old["ends"] <= now < row["ends"]:
            store.remove_metrics(conn, ("gift.earned." + key, "gift.claimed." + key))
            row["id"] = uuid4().hex
    store.replace(conn, rows, definitions)


def configuration(db, catalog, changes=None):
    with core.transaction(db, write=changes is not None) as conn:
        version = store.revision(conn)
        items = store.items(conn)
        if changes is not None:
            validate(changes["rows"], catalog, items, material_map(changes["materials"]))
            periods = sorted((row["starts"], row["ends"]) for row in changes["rows"] if row["kind"] == "sugoroku")
            if any(end > start for (_, end), (start, _) in zip(periods, periods[1:])):
                raise ValueError("大富翁活动时间不能重叠")
            if version != changes["expected"]:
                raise Conflict
            _publish(conn, changes["rows"], changes["materials"], server_clock.unix_seconds())
            version = store.revision(conn)
        return version, items, store.campaigns(conn), store.materials(conn)


def text(s):
    return isinstance(s, str) and "\0" not in s


def available(key, row):
    return (row and not row.get("resource_only") and valid_collection_number(row.get("collection_no", 0))
            and row.get("model_id", 0) > 0 and "param" in row and "awake_param" in row
            and not character_collection.is_artwork_only(key, row))


def material_map(rows):
    result = {}
    if not isinstance(rows, list):
        raise ValueError("进化素材必须为列表")
    for row in rows:
        if (not isinstance(row, dict) or set(row) != set(store.MATERIAL)
                or not is_client_int(row["id"], 1) or row["id"] in result
                or not all(is_client_int(row[k]) for k in store.MATERIAL[1:5])
                or not text(row["name"]) or not row["name"].strip() or not text(row["description"])):
            raise ValueError("进化素材定义不完整或编号重复")
        result[row["id"]] = tuple(row[k] for k in store.MATERIAL[1:])
    return result


def validate(rows, catalog, items, materials):
    if not isinstance(rows, list):
        raise ValueError("礼包必须为列表")
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {*store.CAMPAIGN, "rewards"}
                or not all(text(row[k]) for k in ("id", "title", "msg"))
                or row["kind"] not in ("all", "return", "sugoroku") or not is_client_int(row["starts"])
                or not is_client_int(row["ends"]) or row["starts"] >= row["ends"]
                or not is_client_int(row["days"]) or (row["kind"] == "return") != (row["days"] > 0)
                or not isinstance(row["rewards"], list) or not row["rewards"]):
            raise ValueError("请检查活动类型、起止时间、离线天数及奖励清单")
        if row["kind"] == "sugoroku" and len(row["rewards"]) != 1:
            raise ValueError("大富翁每期只能指定一名武将")
        for r in row["rewards"]:
            if (not isinstance(r, dict) or set(r) != set(store.REWARD) or not is_client_int(r["amount"], 1)
                    or not is_client_int(r["level"]) or not is_client_int(r["id"])):
                raise ValueError("奖励编号、数量或等级无效")
            kind, key = r["kind"], r["id"]
            if row["kind"] == "sugoroku" and (kind != "character" or r["amount"] != 1 or r["level"] != 1):
                raise ValueError("大富翁活动格只发放一张 1 级武将")
            if row["kind"] == "return" and kind != "item":
                raise ValueError("回归礼包只能配置使用道具")
            if kind == "character":
                unit = catalog.get(key)
                if not available(key, unit):
                    raise ValueError("武将不可用")
                validate_character_level(r["level"], unit["param"]["em_maxlv"])
            elif r["level"] or not (
                    (kind == "item" and key in items and items[key][1].strip())
                    or (kind == "material" and key in materials)
                    or (kind in ("money", "friend", "anitama") and key == 0)):
                raise ValueError("请指定有效的奖励类型与资源")


def board_character(tx, now):
    rows = store.campaigns(tx, now, kinds=("sugoroku",))
    if not rows:
        return 0
    if len(rows) != 1 or len(rows[0]["rewards"]) != 1:
        raise LookupError("invalid sugoroku schedule")
    reward = rows[0]["rewards"][0]
    if reward["kind"] != "character" or reward["amount"] != 1 or reward["level"] != 1 or reward["id"] <= 0:
        raise LookupError("invalid sugoroku reward")
    return reward["id"]


def _item_count(tx, user, key, props):
    held = store.item_balance(tx, user, key)
    if held and held[1] != props[0]:
        raise ValueError("conflicting item type")
    return held[0] if held else 0


def fits(tx, user, rewards, items, materials):
    counts = {}
    units = sum(r["amount"] for r in rewards if r["kind"] == "character")
    stock = tx.character_count(user) if units else 0
    limits = shop_limits.saved_limits(tx, user)
    if stock + units > limits["storage"]:
        return False
    for r in rewards:
        kind, key = r["kind"], r["id"]
        if kind not in ("material", "item"):
            continue
        pair = kind, key
        if pair not in counts:
            if kind == "material":
                held = tx.evolution_item_details(user, key)
                if held and material_conflicts(held[1:], materials[key]):
                    raise ValueError("conflicting material definition")
                counts[pair] = held[0] if held else 0
            else:
                counts[pair] = _item_count(tx, user, key, items[key])
        counts[pair] += r["amount"]
        if counts[pair] > (limits["evo_item_max"] if kind == "material" else MAX_CLIENT_INT):
            return False
    return True


def grant(tx, user, r, characters, items, materials, now, *, uid=None, title=None):
    kind, key, amount = r["kind"], r["id"], r["amount"]
    if kind in ("friend", "money", "anitama"):
        result = automatic_rewards.credit(tx, user, kind, amount, uid=uid, title=title or "全員プレゼント",
                                          timestamp=datetime.fromtimestamp(now, timezone.utc))
        if result is None:
            return None
        if kind == "friend":
            return dict(friendpoints=result.amount, friendpointsNow=result.balance)
        if kind == "money":
            return dict(money=result.amount, moneyNow=result.balance)
        return dict(anitama=result.amount)
    if kind == "character":
        for _ in range(amount):
            unit = characters.grant(key, level=r["level"])
        p = unit["param"]
        return dict(em_id=p["em_id"], em_lv=r["level"], em_num=amount, em_name=p["em_name"],
                    em_attribute=p["em_attribute"], em_icon=p["model_id"])
    if kind == "material":
        held = tx.evolution_item_details(user, key)
        total = (held[0] if held else 0) + amount
        props = materials[key]
        tx.save_material(user, key, total, now, props, acquired=True)
        return dict(evolveitem_id=key, evolveitem_num=amount, evolveitem_name=props[4],
                    evolveitem_icon=props[1], evolveitem_numNow=total)
    return grant_item(tx, user, key, amount, items[key])


def grant_item(tx, user, key, amount, props=None):
    # 战斗票券要求道具编号与使用类型一致。配置礼包允许不同编号映射到同一使用类型。
    if props is None:
        row = store.item(tx, key)
        if not row or row[1] != key:
            raise LookupError("item unavailable")
        props = row[1:]
    total = _item_count(tx, user, key, props) + amount
    if not is_client_int(total):
        raise LookupError("item storage full")
    store.put_item(tx, user, key, total, props)
    return dict(use_item_id=props[0], use_item_num=amount, use_item_name=props[1],
                use_item_icon=props[4], use_item_numNow=total)


def request(db, user, catalog):
    result = dict(allGiftList=[], inviteGiftList=[], mobaFriendGiftList=[],
                  startPlayGiftList=[], comebackGiftList=[], preEntry=False)
    with _claim_gate, core.transaction(db, Activities) as tx:
        state = tx.tutorial_state(user)
        if state is None:
            return None
        if not state[1]:
            return result
        now = server_clock.unix_seconds()
        conn = store.claim_reader(tx)
        rows = store.campaigns(conn, now, kinds=("all", "return"))
        if not rows:
            return result
        items, materials = store.items(conn), material_map(store.materials(conn))
        characters = character_inventory.GrantBatch(tx, user, catalog)
        for row in rows:
            key = row["id"]
            everyone = row["kind"] == "all"
            earned = 1 if everyone else tx.value(user, "gift.earned." + key)
            claimed = "gift.claimed." + key
            for seq in range(tx.value(user, claimed), earned):
                validate([row], catalog or {}, items, materials)
                if not fits(tx, user, row["rewards"], items, materials):
                    break
                for index, reward in enumerate(row["rewards"]):
                    entry = grant(tx, user, reward, characters, items, materials, now,
                                  uid=f"gift-{key}-{seq}-{index}", title=row["title"])
                    if entry is not None:
                        if everyone:
                            result["allGiftList"].append(dict(entry, title=row["title"], msg=row["msg"]))
                        else:
                            result["comebackGiftList"].append(entry)
                counters.put(tx, user, claimed, seq + 1)
    return result
