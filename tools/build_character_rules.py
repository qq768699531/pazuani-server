"""从核对资料生成 MySQL 定义。python -m tools.build_character_rules --write 更新种子。"""

import argparse
from collections import Counter
from itertools import product
import json

from database.evolution_materials import BY_NAME
from database.mysql_definitions import SEED
from tools.character_data import character_reference
from tools.character_data.character_sources import research_data


# [形态记录](../docs/FC2.md) 双向指认且升一星才建立路线。保留两端已核实的异名。
def evolution_pairs():
    rows = research_data.fc2

    # A spelling may also be the name of a different star level (No.575/576).
    def labels(row):
        names = {row["name"], row.get("alias"), *row.get("nameOptions", ())}
        return [(name, row.get("stars")) for name in names if name]

    counts = Counter(label for row in rows for label in labels(row))
    known = {label: row for row in rows if row["number"] and not row.get("ambiguous") and "model" in row and "stars" in row
             for label in labels(row) if counts[label] == 1}

    def identities(row):
        names = set(row.get("nameOptions", [row["name"]]))
        # accept the reviewed spelling only on the same FC2 endpoint.
        match = character_reference.records().get(row["model"])
        if (match and character_reference.reviewed(match) and int(match["previous_no"]) == row["number"]
                and match["previous_name"] in names and int(match["Rarity"]) == row["stars"]):
            names.add(match["Japanese"])
        pair = character_reference.shiny_pairs().get(row["model"])
        if pair:
            title, star, _ = character_reference.base_fields(pair[0])
            if (star or 1) == row["stars"]:
                names.add(title + "＋")
        return [(row["number"], row["model"], name, row["stars"]) for name in names]

    pairs = set()
    for row in rows:
        if not row.get("next") or "stars" not in row:
            continue
        target = known.get((row.get("next"), row["stars"] + 1))
        if target and known.get((target.get("previous"), row["stars"])) is row:
            pairs.update(product(identities(row), identities(target)))
    return pairs


def recipes():
    return {(row["number"], row["model"]): tuple(row["materials"]) for row in research_data.fc2
            if row.get("number") and row.get("model") and row.get("materials")
            and not row.get("ambiguous") and all(name in BY_NAME for name in row["materials"])}


def tables():
    levels = sorted([int(model), row["appearanceAt"]] for model, row in research_data.panels.items()
                    if "appearanceAt" in row)
    # 普通战也可使用关卡单独指定的攻血。保留缺失值，不能拿模板属性补齐。
    elements = {"炎": 0, "氷": 1, "嵐": 2, "聖": 3, "魔": 4}
    profiles = sorted([row["model"], row["number"], row["name"], elements[row["attribute"]],
                       row.get("hp"), row.get("attack")] for row in research_data.fc2
                      if row.get("number") and row.get("model") and row.get("attribute"))
    routes = sorted([*src, *dst] for src, dst in evolution_pairs())
    materials = sorted([book, model, slot, BY_NAME[name][0], name]
                       for (book, model), names in recipes().items()
                       for slot, name in enumerate(names, 1))
    return {
        "character_appearances": {"columns": ["model_id", "unlock_level"], "rows": levels},
        "battle_profiles": {"columns": ["model_id", "book_no", "name", "attribute", "hp", "attack"],
                            "rows": profiles},
        "evolution_routes": {"columns": ["src_book", "src_model", "src_name", "src_stars",
                                         "dst_book", "dst_model", "dst_name", "dst_stars"], "rows": routes},
        "evolution_recipes": {"columns": ["book_no", "model_id", "slot_no", "material_id", "name"],
                              "rows": materials},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    seed = json.loads(SEED.read_bytes())
    rules = tables()
    if args.write:
        seed.update(rules)
        parts = []
        for name, entry in seed.items():
            columns = json.dumps(entry["columns"])
            rows = ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in entry["rows"])
            parts.append(f'"{name}":{{"columns":{columns},"rows":[\n{rows}\n]}}')
        SEED.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8", newline="\n")
    elif any(seed.get(name) != entry for name, entry in rules.items()):
        raise SystemExit("武将规则与数据库种子不一致")
    for name, entry in rules.items():
        print(name, len(entry["rows"]))


if __name__ == "__main__":
    main()
