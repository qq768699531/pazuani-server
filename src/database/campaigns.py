"""普通战按配置顺序解锁。波次、同波站位和掉落顺序均属于关卡定义。"""

import json

from database import core, tables


COLUMNS = tables.NormalCampaign.columns()
FIELDS = COLUMNS[2:-4]


def ordinary(db):
    db = core.session(db)
    if not hasattr(db, "execute"):
        with core.connect(db) as conn:
            return ordinary(conn)
    rows = []
    for area in db.reader().find(tables.NormalCampaign, order_by=(tables.NormalCampaign.position,)):
        row = json.loads(area.options)
        row.update({field: getattr(area, field) for field in FIELDS})
        row.update(area_id=area.area_id, requires=json.loads(area.prerequisites), enemies=json.loads(area.enemies))
        if area.drops is not None:
            row["drops"] = json.loads(area.drops)
        rows.append(row)
    return rows


def quest_override(db):
    row = core.session(db).reader().get(tables.QuestMapOverride, id=1)
    if row:
        return json.loads(row.map_data), json.loads(row.boards)
