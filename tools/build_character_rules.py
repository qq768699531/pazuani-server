from collections import Counter
from itertools import product

from game.evolution_materials import BY_NAME, SPECIAL_MATERIALS
from tools import build_awakening_rules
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


def ordinary_recipes(routes):
    """Fill only reviewed source forms. Special materials cannot be replaced by ordinary ones."""
    sources = {(book, model, stars) for book, model, _, stars, *_ in routes}
    result = {}
    # FC2 No.21–27、103–119、413/420/422/423、125/216/431 同阶常见组合。
    patterns = {1: "0", 2: "17", 3: "2233", 4: "34456", 5: "34566"}
    suffixes = ("丸薬", "の枝", "の般若仮面", "の家紋", "の魂", "の印籠", "の神酒", "の木")
    for row in research_data.fc2:
        book, model, stars = row.get("number"), row.get("model"), row.get("stars")
        if row.get("ambiguous") or (book, model, stars) not in sources:
            continue
        names = row.get("materials")
        if names:
            names = tuple(name.replace("の丸薬", "丸薬") for name in names)
        else:
            attr = row.get("attribute")
            if stars not in patterns or attr not in ("炎", "氷", "嵐", "聖", "魔") or "＋" in row["name"]:
                continue
            pattern = patterns[stars]
            if stars == 2 and "僧" in row["name"]:
                pattern = "77"
            if stars == 4 and row.get("maxLevel", 0) and row["maxLevel"] <= 40:
                pattern = "335" if "上忍" in row["name"] else "223"
            names = tuple(attr + suffixes[int(i)] for i in pattern)
        if 1 <= len(names) <= 5 and all(name in BY_NAME for name in names):
            result[book, model] = names
    return result


def complete_recipes(data):
    # docs/BILIBILI.md P3 07:52。仅当库中两端身份均匹配时由 routes 开放。
    routes = data["evolution_routes"]["rows"]
    if not any(row[:2] == [5028, 7687] for row in routes):
        routes.append([5028, 7687, "を組の頭・町田辰五郎", 6, 5029, 7688, "禁裏御守衛総督・町田辰五郎", 7])
    rows = data["evolution_recipes"]["rows"]
    existing = {(book, model) for book, model, *_ in rows}
    if (5028, 7687) not in existing:
        slots = ("青の龍玉", "青の龍玉", "白の龍玉", "黒の龍玉", "虹の龍玉")
        rows.extend([5028, 7687, slot, SPECIAL_MATERIALS[name][0], name]
                    for slot, name in enumerate(slots, 1))
    for (book, model), names in sorted(ordinary_recipes(data["evolution_routes"]["rows"]).items()):
        if (book, model) not in existing:
            rows.extend([book, model, slot, BY_NAME[name][0], name]
                        for slot, name in enumerate(names, 1))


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
    rules = build_awakening_rules.build()
    awakening = sorted([kind, int(key), int(slot), name, level]
                       for kind, entries in (("book", rules["books"]), ("model", rules["models"]))
                       for key, stages in entries.items() for slot, (name, level) in stages.items())
    return {
        "awakening_rules": {"columns": ["identity_type", "identity_id", "slot_no", "skill_name", "unlock_level"],
                            "rows": awakening},
        "character_appearances": {"columns": ["model_id", "unlock_level"], "rows": levels},
        "battle_profiles": {"columns": ["model_id", "book_no", "name", "attribute", "hp", "attack"],
                            "rows": profiles},
        "evolution_routes": {"columns": ["src_book", "src_model", "src_name", "src_stars",
                                         "dst_book", "dst_model", "dst_name", "dst_stars"], "rows": routes},
        "evolution_recipes": {"columns": ["book_no", "model_id", "slot_no", "material_id", "name"],
                              "rows": materials},
    }
