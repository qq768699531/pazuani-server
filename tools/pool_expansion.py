"""已核对形态的常驻招募候选。导入须持有整组名单的预期版本。"""
from collections import Counter
import csv
from pathlib import Path

from game import draw_pools, gacha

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
    for key, (star, _, _) in cards.items():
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
