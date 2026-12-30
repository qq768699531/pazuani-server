"""v63000 automatic gift grants."""
# INetReqGiftParamList 返回礼包列表，资格与领取凭据独立于按月签到。
# 首页并发打开时，记录领取与写入库存须一起提交。
# [资料来源](../../docs/SOURCES.md#赠礼与抽取)
from datetime import datetime, timezone
from threading import Lock

from database import activities, gift_store as store
from database.character import CharacterInventoryTransaction
from database.gacha import GachaTransaction
from game import character_collection
from game import gacha
from game import server_clock
from game import shop_limits
from game import automatic_rewards


# A first claim can lock the same empty inventory and progress ranges for
# different users. Queue only 005 before taking a connection, not grant()
# itself, which also runs inside battle and mail transactions.
_claim_gate = Lock()


def number(n, minimum=0):
    return type(n) is int and minimum <= n < 2**31


def text(s):
    return isinstance(s, str) and "\0" not in s


def available(key, row):
    return (row and not row.get("resource_only") and store.valid_collection_number(row.get("collection_no", 0))
            and row.get("model_id", 0) > 0 and "param" in row and "awake_param" in row
            and not character_collection.is_artwork_only(key, row))


def material_map(rows):
    result = {}
    if not isinstance(rows, list):
        raise ValueError("进化素材必须为列表")
    for row in rows:
        if (not isinstance(row, dict) or set(row) != set(store.MATERIAL)
                or not number(row["id"], 1) or row["id"] in result
                or not all(number(row[k]) for k in store.MATERIAL[1:5])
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
                or row["kind"] not in ("all", "return") or not number(row["starts"])
                or not number(row["ends"]) or row["starts"] >= row["ends"]
                or not number(row["days"]) or (row["kind"] == "return") != (row["days"] > 0)
                or not isinstance(row["rewards"], list) or not row["rewards"]):
            raise ValueError("请检查活动类型、起止时间、离线天数及奖励清单")
        for r in row["rewards"]:
            if (not isinstance(r, dict) or set(r) != set(store.REWARD) or not number(r["amount"], 1)
                    or not number(r["level"]) or not number(r["id"])):
                raise ValueError("奖励编号、数量或等级无效")
            kind, key = r["kind"], r["id"]
            if row["kind"] == "return" and kind != "item":
                raise ValueError("回归礼包只能配置使用道具")
            if kind == "character":
                unit = catalog.get(key)
                if not available(key, unit):
                    raise ValueError("武将不可用")
                store.validate_character_level(r["level"], unit["param"]["em_maxlv"])
            elif r["level"] or not (
                    (kind == "item" and key in items and items[key][1].strip())
                    or (kind == "material" and key in materials)
                    or (kind in ("money", "friend", "anitama") and key == 0)):
                raise ValueError("请指定有效的奖励类型与资源")


def admin(server, changes=None):
    catalog = server.character_catalog or {}
    with store.admin_configuration(server.db, publish=changes is not None) as conn:
        version = store.revision(conn)
        items = store.items(conn)
        if changes is not None:
            validate(changes["rows"], catalog, items, material_map(changes["materials"]))
            store.replace(conn, changes["rows"], changes["materials"], changes["expected"],
                          now=server_clock.unix_seconds())
            version = store.revision(conn)
        rows, materials = store.campaigns(conn), store.materials(conn)
    return dict(revision=version, rows=rows, materials=materials,
                items=[dict(id=k, name=v[1], detail=f"使用类型 {v[0]}") for k, v in items.items()],
                characters=[dict(id=k, name=v["name"], detail=f"最高等级 {v['param']['em_maxlv']}")
                            for k, v in catalog.items() if available(k, v)])


def fits(tx, user, rewards, items, materials):
    conn = tx.definition_connection()
    counts = {}
    units = sum(r["amount"] for r in rewards if r["kind"] == "character")
    stock = CharacterInventoryTransaction(conn).character_count(user) if units else 0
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
                if held and store.material_conflicts(held[1:], materials[key]):
                    raise ValueError("conflicting material definition")
            else:
                held = store.item_balance(conn, user, key)
                if held and held[1] != items[key][0]:
                    raise ValueError("conflicting item type")
            counts[pair] = held[0] if held else 0
        counts[pair] += r["amount"]
        if counts[pair] > (limits["evo_item_max"] if kind == "material" else 2**31 - 1):
            return False
    return True


def grant(tx, user, r, characters, items, materials, now, uid, title):
    conn = tx.definition_connection()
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
        if held:
            tx.set_gift_item_count(user, key, total)
        else:
            tx.add_gift_item(user, key, total, now, props)
        return dict(evolveitem_id=key, evolveitem_num=amount, evolveitem_name=props[4],
                    evolveitem_icon=props[1], evolveitem_numNow=total)
    held = store.item_balance(conn, user, key)
    total = (held[0] if held else 0) + amount
    props = items[key]
    store.put_item(conn, user, key, total, props)
    return dict(use_item_id=props[0], use_item_num=amount, use_item_name=props[1],
                use_item_icon=props[4], use_item_numNow=total)


def request(db, user, catalog):
    result = dict(allGiftList=[], inviteGiftList=[], mobaFriendGiftList=[],
                  startPlayGiftList=[], comebackGiftList=[], preEntry=False)
    with _claim_gate, activities.transaction(db) as tx:
        state = tx.tutorial_state(user)
        if state is None:
            return None
        if not state[1]:
            return result
        now = server_clock.unix_seconds()
        conn = store.claim_reader(tx.definition_connection())
        rows = store.campaigns(conn, now)
        if not rows:
            return result
        items, materials = store.items(conn), material_map(store.materials(conn))
        characters = gacha.GrantBatch(GachaTransaction(tx.definition_connection()), user, catalog)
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
                                  f"gift-{key}-{seq}-{index}", row["title"])
                    if entry is not None:
                        if everyone:
                            result["allGiftList"].append(dict(entry, title=row["title"], msg=row["msg"]))
                        else:
                            result["comebackGiftList"].append(entry)
                tx.put(user, claimed, seq + 1)
    return result
