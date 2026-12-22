"""Gift configuration and daily eligibility. Callers own the write transaction."""
from uuid import uuid4

from .core import _sql, shared_reader

CAMPAIGN = ("id", "kind", "title", "msg", "starts", "ends", "days")
REWARD = ("kind", "id", "amount", "level")
MATERIAL = ("id", "category", "icon", "price", "anitama", "name", "description")


class Conflict(Exception):
    pass


def login(tx, user, now):
    day = now // 86400
    previous = tx.value(user, "gift.login", -1)
    if previous >= day:
        return
    tx.put(user, "gift.login", day)
    if previous >= 0:
        conn = shared_reader(tx.definition_connection())
        for campaign, in conn.execute(_sql("gift_qualified"), (now, now, day - previous)).fetchall():
            key = "gift.earned." + campaign
            tx.put(user, key, tx.value(user, key) + 1)


def claim_reader(connection):
    # Take the revision first, as admin publication does, before items and campaigns.
    reader = shared_reader(connection)
    revision(reader)
    return reader


def campaigns(conn, now=None):
    cursor = (conn.execute(_sql("gift_campaigns")) if now is None else
              conn.execute(_sql("gift_active"), (now, now)))
    rows = [dict(zip(CAMPAIGN, row, strict=True)) for row in cursor]
    for row in rows:
        row["rewards"] = [dict(zip(REWARD, r, strict=True))
                          for r in conn.execute(_sql("gift_rewards"), (row["id"],))]
    return rows


def validate_character_level(level, maximum):
    if not 1 <= level <= maximum:
        raise ValueError(f"武将奖励等级 {level} 超出范围 1–{maximum}")


def check_scheduled_levels(reader, character, maximum, now):
    for campaign, ordinal, level in reader.execute(_sql("scheduled_character_rewards"), (now, character)):
        try:
            validate_character_level(level, maximum)
        except ValueError as error:
            raise ValueError(f"活动 {campaign} 第 {ordinal + 1} 项武将 {character}，{error}") from error


def materials(conn):
    return [dict(zip(MATERIAL, row, strict=True)) for row in conn.execute(_sql("gift_materials"))]


def items(conn):
    return {r[0]: tuple(r[1:]) for r in conn.execute(_sql("list_item_master"))}


def item_balance(conn, user, key):
    return conn.execute(_sql("gift_item_balance"), (user, key)).fetchone()


def put_item(conn, user, key, total, props):
    conn.execute(_sql("put_item_01"), (user, key, total, *props))


def revision(conn):
    return str(conn.execute(_sql("gift_revision")).fetchone()[0])


def material_conflicts(held, configured):
    return [field for field, old, new in zip(MATERIAL[1:], held, configured, strict=True) if old != new]


def _check_materials(conn, definitions):
    if not definitions:
        return
    proposed = {row["id"]: tuple(row[k] for k in MATERIAL[1:]) for row in definitions}
    for key, *held in conn.execute(_sql("gift_inventory_materials")):
        if key in proposed:
            conflicts = material_conflicts(held, proposed[key])
            if conflicts:
                raise ValueError(f"进化素材 {key} 与玩家库存冲突，字段 {', '.join(conflicts)}")


def replace(conn, rows, definitions, expected, *, now):
    if revision(conn) != expected:
        raise Conflict
    _check_materials(conn, definitions)
    existing = {row["id"]: row for row in campaigns(conn)}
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
            conn.execute(_sql("gift_retire_eligibility"), ("gift.earned." + key, "gift.claimed." + key))
            row["id"] = uuid4().hex
    for key in ("gift_clear_rewards", "gift_clear_campaigns", "gift_clear_materials"):
        conn.execute(_sql(key))
    for mat in definitions:
        conn.execute(_sql("gift_insert_material"), tuple(mat[k] for k in MATERIAL))
    for pos, row in enumerate(rows):
        conn.execute(_sql("gift_insert_campaign"), (row["id"], pos, *(row[k] for k in CAMPAIGN[1:])))
        conn.executemany(_sql("gift_insert_reward"), [
            (row["id"], i, *(reward[k] for k in REWARD)) for i, reward in enumerate(row["rewards"])])
    conn.execute(_sql("gift_advance"))
