"""礼包配置、领取记录及道具库存读写。"""

from sqlalchemy import delete, select, update

from . import tables
from .tables import (
    ActivityProgress as Metric, EvolutionItems as Item, GiftCampaigns as Campaign,
    GiftRewards as Reward, GiftRevision as Revision,
)

CAMPAIGN = ("id", "kind", "title", "msg", "starts", "ends", "days")
REWARD = ("kind", "id", "amount", "level")
MATERIAL = ("id", "category", "icon", "price", "anitama", "name", "description")


class Conflict(Exception):
    pass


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


def return_campaigns(conn, now, offline_days):
    return conn.execute(select(Campaign.id).where(
                Campaign.kind == "return", Campaign.starts <= now, Campaign.ends > now,
                Campaign.offline_days <= offline_days)).fetchall()


def scheduled_rewards(reader, character, now):
    return reader.execute(select(Campaign.id, Reward.ordinal, Reward.unit_level)
            .join(Reward, Reward.campaign == Campaign.id)
            .where(Campaign.ends > now, Reward.kind == "character", Reward.resource_id == character)
            .order_by(Campaign.position_no, Reward.ordinal))


def held_materials(conn):
    return conn.reader().execute(select(
            Item.evo_item_id, Item.ctgry_id, Item.icon_id, Item.price, Item.anitama,
            Item.evolveitem_name, Item.evolveitem_message).distinct())


def remove_metrics(conn, keys):
    conn.execute(delete(Metric).where(Metric.metric.in_(keys)))


def replace(conn, rows, definitions):
    conn.replace_all(tables.GiftMaterials, (tables.GiftMaterials(**mat) for mat in definitions))
    conn.replace_all(tables.GiftCampaigns, (
        tables.GiftCampaigns(row["id"], pos, *(row[k] for k in CAMPAIGN[1:]))
        for pos, row in enumerate(rows)))
    conn.replace_all(tables.GiftRewards, (
        tables.GiftRewards(row["id"], i, *(reward[k] for k in REWARD))
        for row in rows for i, reward in enumerate(row["rewards"])))
    conn.execute(update(Revision).where(Revision.id == 1).values(revision=Revision.revision + 1))
