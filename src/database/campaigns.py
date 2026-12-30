"""普通战按配置顺序解锁。波次、同波站位和掉落顺序均属于关卡定义。"""

import json

from database import core


FIELDS = ("stage_id", "stage_name", "area_name", "adv_part_id", "area_consumption", "money",
          "exp", "bg_id", "bgm_id", "boss_bgm_id", "game_time")
COLUMNS = ("area_id", "position", *FIELDS, "prerequisites", "enemies", "drops", "options")


def ordinary(db):
    if not hasattr(db, "execute"):
        with core.connect(db) as conn:
            return ordinary(conn)
    rows = []
    for record in db.execute(f"SELECT {','.join(COLUMNS)} FROM normal_campaign ORDER BY position"):
        area, _, *fields, requires, enemies, drops, options = record
        row = dict(json.loads(options), area_id=area, requires=json.loads(requires), enemies=json.loads(enemies))
        row.update(zip(FIELDS, fields))
        if drops is not None:
            row["drops"] = json.loads(drops)
        rows.append(row)
    return rows


def quest_override(db):
    row = db.execute("SELECT map_data,boards FROM quest_map_override WHERE id=1").fetchone()
    if row:
        return json.loads(row[0]), json.loads(row[1])
