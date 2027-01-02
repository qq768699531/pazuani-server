"""已核对形态的常驻招募候选。导入须持有整组名单的预期版本。"""
from collections import Counter
import csv
from pathlib import Path

from sqlalchemy import delete

from database import core, definitions, gacha as store
from database.tables import DrawMembers
from game import character_definitions, draw_pools, gacha

KINDS = ("friend", "rare", "silver", "gold", "black", "sengoku", "sengoku10", "stepup")


def candidates():
    result = {}
    with Path(__file__).with_name("character_data").joinpath("draw_candidates.tsv").open(encoding="utf8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            key = int(row["id"])
            if key in result:
                raise ValueError("duplicate draw candidate")
            result[key] = int(row["star"]), int(row["model"]), row["name"]
    return result


def expand(kind, original, cards):
    """每档按同一整数倍扩容，概率与保底星级不变。"""
    if kind not in KINDS or not original:
        raise ValueError("unknown or empty roster")
    counts = Counter(original.values())
    groups = {star: [] for star in counts}
    for key, (star, _, name) in cards.items():
        if kind == "silver" and not name.endswith(("＋", "+")):
            continue
        if star in counts and key not in original:
            groups[star].append(key)
    copies = min(len(groups[s]) // n for s, n in counts.items())
    if not copies:
        raise ValueError("not enough eligible candidates")
    result = dict.fromkeys(original, 1)
    for star, keys in groups.items():
        # 战国及阶梯优先收录新系列，普通招募按图鉴早期系列优先。
        if kind in ("sengoku", "sengoku10", "stepup"):
            keys.reverse()
        result.update(dict.fromkeys(keys[:counts[star]*copies], 1))
    return result


def repair_silver(db, *, expected=None):
    """不传 expected 只预览；用预览版本提交。仅修正有名单的等权银池，保留顺序和开关。"""
    with core.transaction(db, write=expected is not None) as tx:
        state = draw_pools.read_roster(tx, "silver")
        original = state["entries"]
        if not original or any(row["weight"] != 1 for row in original):
            raise ValueError("银池为空或不是原等权名单，请人工核对")
        records, indexes = definitions.read_connection(tx.reader(shared=expected is not None))
        catalog = character_definitions.parse(*records, indexes=indexes)
        available = set(gacha.pool_ids(catalog))
        if any(row["id"] not in available or catalog[row["id"]]["name"].startswith("Character ")
               for row in original):
            raise ValueError("银池存在未识别武将，请先核对定义")
        eligible = set(gacha.eligible_ids(catalog, "silver"))
        entries = [row for row in original if row["id"] in eligible]
        removed = [row["id"] for row in original if row["id"] not in eligible]
        added = []
        for model, name in ((393, "服部半蔵＋"), (388, "加藤清正＋")):
            matches = [key for key in eligible if catalog[key]["model_id"] == model]
            if (len(matches) != 1 or catalog[matches[0]]["name"] != name
                    or catalog[matches[0]]["star_level"] != 4):
                raise ValueError(f"银池武将定义不符：{name}")
            key, = matches
            if not any(row["id"] == key for row in entries):
                entries.append(dict(id=key, weight=1))
                added.append(key)
        identities = [(key, catalog[key]["model_id"], catalog[key]["name"], catalog[key]["star_level"])
                      for key in [row["id"] for row in original] + added]
        token = core.revision((state, entries, identities))
        if expected is not None:
            if token != expected:
                raise ValueError("银池版本或候选已变更，请重新预览")
            if entries != original:
                # The general roster editor also disables unrelated empty pools.
                if store.advance(tx, "silver", state["revision"]) != 1:
                    raise ValueError("银池版本已变更，请重新预览")
                if removed:
                    tx.execute(delete(DrawMembers).where(
                        DrawMembers.kind == "silver", DrawMembers.char_id.in_(removed)))
                if added:
                    tx.add_all(DrawMembers(None, "silver", key, 1) for key in added)
                saved = draw_pools.read_roster(tx, "silver")
                if saved != dict(revision=state["revision"] + 1, entries=entries):
                    raise ValueError("银池写入回读不符")
        return dict(revision=token, before=len(original), removed=len(removed), added=added, after=len(entries))


def publish(tx, catalog, expected):
    """同一事务中检查全部名单、模型和人工修改，再交给后台共用的保存入口。"""
    cards = candidates()
    for key, identity in cards.items():
        row = catalog[key]
        if (row["star_level"], row["model_id"], row["name"]) != identity:
            raise ValueError(f"draw candidate changed: {key}")
    sizes = {}
    for kind in KINDS:
        state = draw_pools.read_roster(tx, kind)
        if state["revision"] != expected[kind] or any(e["weight"] != 1 for e in state["entries"]):
            raise ValueError(f"roster changed: {kind}")
        original = {e["id"]: catalog[e["id"]]["star_level"] for e in state["entries"]}
        weights = expand(kind, original, cards)
        entries = [dict(id=k, weight=w) for k, w in weights.items()]
        saved = draw_pools.replace_roster(tx, kind, entries, expected[kind], set(gacha.eligible_ids(catalog, kind)))
        if saved["entries"] != entries:
            raise ValueError(f"roster mismatch: {kind}")
        sizes[kind] = len(entries)
    return sizes
