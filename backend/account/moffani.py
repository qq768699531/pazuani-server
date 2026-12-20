"""Moffani 1.0.2. Cross-version associations are test-compatible, never book assignments."""
import csv
from functools import cache
from pathlib import Path

SOURCE = Path(__file__).with_suffix(".csv")


@cache
def records():
    rows = {}
    ids, books = set(), set()
    with SOURCE.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            model, key, book, attr, stars = (int(row[k]) for k in
                ("ImageID", "ID", "BookNumber", "Attribute", "Rarity"))
            if (min(model, key, book) <= 0 or model in rows or key in ids or book in books
                    or not row["Japanese"].strip() or attr not in range(1, 6) or stars not in range(1, 8)):
                raise ValueError(f"invalid Moffani record {model}")
            ids.add(key)
            books.add(book)
            rows[model] = row
    if len(rows) != 5198:
        raise ValueError("incomplete Moffani 1.0.2 table")
    return rows


def reviewed(row):
    return bool(row["previous_no"]) and 0 <= float(row["rgb_mae_max"]) < 3 and 0 <= float(row["alpha_mae"]) < 1


# Test-compatible portrait matches. The columns are model IDs, never book numbers.
SHINY_SOURCE = SOURCE.with_name("shiny.csv")
SELECTED = {116: "幻聖果心居士", 504: "新選組・土方歳三"}
# Original and mirrored forms absent from the commemorative edition.
# Values are name, star_id and em_attribute. Zero retains the template for unknown stars.
OTHER_BASES = {
    580: ("晴嵐ネッキー", 4, 2), 10004: ("晴嵐ネッキー", 4, 2),
    10000: ("直江兼続", 5, 1), 10002: ("義将・直江兼続", 6, 1),
    10022: ("大南公・楠木正成", 6, 1),
    5071: ("ＣＣシショウ", 0, 2), 10050: ("ＣＣシショウ", 0, 2),
    5072: ("ＣＣチュウ", 3, 2), 10051: ("ＣＣチュウ", 3, 2),
}


def base_fields(model):
    if model in OTHER_BASES:
        return OTHER_BASES[model]
    row = records()[model]
    stars = int(row["Rarity"])
    return SELECTED.get(model, row["Japanese"]), 0 if stars == 1 else stars, int(row["Attribute"]) - 1


@cache
def shiny_pairs():
    pairs, used = {}, set()
    with SHINY_SOURCE.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            base, shiny = int(row["base"]), int(row["shiny"])
            if (base == shiny or min(base, shiny) <= 0 or {base, shiny} & used
                    or shiny in records() or base not in OTHER_BASES and not reviewed(records()[base])):
                raise ValueError(f"invalid shiny pair {base}, {shiny}")
            pairs[shiny] = base, row
            used.update((base, shiny))
    return pairs


def shiny_evidence():
    for model, (base, row) in shiny_pairs().items():
        name, star, attr = base_fields(base)
        card = dict(name=name + "＋", attribute="炎氷嵐聖魔"[attr], pair=dict(row, source=base, name=name))
        if star or base in records():
            card["stars"] = star or 1
        yield "闪光配对", None, model, card, [f"shiny.csv#shiny={model}"]


def evidence():
    for model, row in records().items():
        card = dict(name=row["Japanese"], attribute="炎氷嵐聖魔"[int(row["Attribute"]) - 1],
                    stars=int(row["Rarity"]), moffaniId=int(row["ID"]), moffaniBook=int(row["BookNumber"]),
                    spImageId=int(row["SpImageID"]), seriesId=int(row["SeriesID"]))
        yield "纪念版立绘", None, model, card, [f"moffani.csv#ImageID={model}"]
