"""Gift configuration and daily eligibility. Callers own the write transaction."""

from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import delete, select, update

from . import core, tables
from .tables import (
    ActivityProgress as Metric, EvolutionItems as Item, GiftCampaigns as Campaign,
    GiftRewards as Reward, GiftRevision as Revision,
)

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
        conn = tx.definition_connection().reader(shared=True)
        for campaign, in conn.execute(select(Campaign.id).where(
                Campaign.kind == "return", Campaign.starts <= now, Campaign.ends > now,
                Campaign.offline_days <= day - previous)).fetchall():
            key = "gift.earned." + campaign
            tx.put(user, key, tx.value(user, key) + 1)


@contextmanager
def admin_configuration(db, *, publish):
    if publish:
        with core._write_transaction(db) as conn:
            yield conn
    else:
        with core.connect(db) as conn, conn:
            yield conn.reader()


def claim_reader(connection):
    # Take the revision first, as admin publication does, before items and campaigns.
    reader = connection.reader(shared=True)
    revision(reader)
    return reader


def campaigns(conn, now=None):
    campaign, reward = tables.GiftCampaigns, tables.GiftRewards
    statement = (select(campaign, reward.ordinal, reward.kind.label("reward_kind"),
                        reward.resource_id, reward.amount, reward.unit_level)
                 .outerjoin(reward, reward.campaign == campaign.id)
                 .order_by(campaign.position_no, reward.ordinal))
    if now is not None:
        statement = statement.where(campaign.starts <= now, campaign.ends > now)
    rows = {}
    for row in conn.mappings(statement):
        key = row["id"]
        if key not in rows:
            rows[key] = dict(id=key, kind=row["kind"], title=row["title"], msg=row["msg"],
                             starts=row["starts"], ends=row["ends"], days=row["offline_days"], rewards=[])
        if row["ordinal"] is not None:
            rows[key]["rewards"].append(dict(kind=row["reward_kind"], id=row["resource_id"],
                                             amount=row["amount"], level=row["unit_level"]))
    return list(rows.values())


def validate_character_level(level, maximum):
    if not 1 <= level <= maximum:
        raise ValueError(f"武将奖励等级 {level} 超出范围 1–{maximum}")


def valid_collection_number(number):
    return number > 0


def check_scheduled_rewards(reader, character, now, *, maximum=None, collection_no=None):
    for campaign, ordinal, level in reader.execute(select(Campaign.id, Reward.ordinal, Reward.unit_level)
            .join(Reward, Reward.campaign == Campaign.id)
            .where(Campaign.ends > now, Reward.kind == "character", Reward.resource_id == character)
            .order_by(Campaign.position_no, Reward.ordinal)):
        try:
            if collection_no is not None and not valid_collection_number(collection_no):
                raise ValueError("礼包武将需要正数图鉴号")
            if maximum is not None:
                validate_character_level(level, maximum)
        except ValueError as error:
            raise ValueError(f"活动 {campaign} 第 {ordinal + 1} 项武将 {character}，{error}") from error


def materials(conn):
    return [dict(zip(MATERIAL, row, strict=True)) for row in conn.fetch(
                        tables.GiftMaterials, order_by=(tables.GiftMaterials.id,))]


def items(conn):
    return {r[0]: tuple(r[1:]) for r in conn.fetch(tables.ItemMaster, order_by=(tables.ItemMaster.item_id,))}


def item_balance(conn, user, key):
    return conn.fetch(
               tables.PlayerItems, tables.PlayerItems.num, tables.PlayerItems.use_item_id, user_id=user,
               item_id=key).fetchone()


def put_item(conn, user, key, total, props):
    conn.sync(tables.PlayerItems(user, key, total, *props))


def revision(conn):
    return str(conn.fetch(tables.GiftRevision, tables.GiftRevision.revision, id=1).fetchone()[0])


def material_conflicts(held, configured):
    return [field for field, old, new in zip(MATERIAL[1:], held, configured, strict=True) if old != new]


def _check_materials(conn, definitions):
    if not definitions:
        return
    proposed = {row["id"]: tuple(row[k] for k in MATERIAL[1:]) for row in definitions}
    for key, *held in conn.reader().execute(select(
            Item.evo_item_id, Item.ctgry_id, Item.icon_id, Item.price, Item.anitama,
            Item.evolveitem_name, Item.evolveitem_message).distinct()):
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
            conn.execute(delete(Metric).where(Metric.metric.in_(("gift.earned." + key, "gift.claimed." + key))))
            row["id"] = uuid4().hex
    conn.replace_all(tables.GiftMaterials, (tables.GiftMaterials(**mat) for mat in definitions))
    conn.replace_all(tables.GiftCampaigns, (
        tables.GiftCampaigns(row["id"], pos, *(row[k] for k in CAMPAIGN[1:]))
        for pos, row in enumerate(rows)))
    conn.replace_all(tables.GiftRewards, (
        tables.GiftRewards(row["id"], i, *(reward[k] for k in REWARD))
        for row in rows for i, reward in enumerate(row["rewards"])))
    conn.execute(update(Revision).where(Revision.id == 1).values(revision=Revision.revision + 1))
