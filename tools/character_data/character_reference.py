"""Commemorative edition 1.0.2. Cross-version associations are provisional, never book assignments."""
import csv
import json
from functools import cache
from pathlib import Path

from tools.character_data.character_sources import research_data, unique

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
                raise ValueError(f"invalid commemorative edition record {model}")
            ids.add(key)
            books.add(book)
            rows[model] = row
    if len(rows) != 5198:
        raise ValueError("incomplete commemorative edition 1.0.2 table")
    return rows


def reviewed(row):
    return bool(row["previous_no"]) and 0 <= float(row["rgb_mae_max"]) < 3 and 0 <= float(row["alpha_mae"]) < 1


# Provisional portrait matches. The columns are model IDs, never book numbers.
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


# Same form in the original client, independently matched to a reviewed portrait.
SAME_FORMS = {
    7232: 7542, 7233: 7543, 7234: 7544, 7235: 7545, 7236: 7546, 7237: 7547,
    7894: 8079, 8583: 8877, 8584: 8878, 8720: 8961, 8721: 8962, 8722: 8963,
    9001: 9192, 9158: 9553, 9159: 9554, 9160: 9555, 9161: 9556, 100132: 100138,
}
# Copies of a shiny portrait do not establish an additional ordinary form.
SHINY_COPIES = {8378: 7874, 8379: 7875, 8498: 7874, 8499: 7875}
MISLABELED = {7232, 7234, 7235, 7237}


def portrait_labels():
    # Reverse only visually checked references. No rarity or gameplay stats inferred.
    for mirror in (10029, 10030, 10065, 10101, 10102, 10103, 10104, 10105):
        row = research_data.portrait_matches[str(mirror)]
        yield row["source"], mirror, row["name"], row["attribute"], row.get("provisional", False)
    for model, attr in ((100035, "炎"), (100036, "氷"), (100037, "嵐"), (100039, "魔")):
        yield model, 100038, research_data.famitsu["100038"]["name"], attr, False


def base_fields(model):
    model = SAME_FORMS.get(model, model)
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
                    or shiny in records() or shiny in SAME_FORMS or shiny in OTHER_BASES
                    or base not in OTHER_BASES and not reviewed(records()[SAME_FORMS.get(base, base)])):
                raise ValueError(f"invalid shiny pair {base}, {shiny}")
            pairs[shiny] = base, row
            used.update((base, shiny))
    for copy, source in SHINY_COPIES.items():
        if copy in used or copy in records() or source not in pairs:
            raise ValueError(f"invalid shiny copy {copy}")
        base, _ = pairs[source]
        pairs[copy] = base, dict(previous="", basis="copy", mirror=source)
    return pairs


def shiny_evidence():
    for model, mirror in SAME_FORMS.items():
        name, star, attr = base_fields(model)
        card = dict(name=name, stars=star or 1, attribute="炎氷嵐聖魔"[attr], mirror=mirror)
        yield "同形态立绘", None, model, card, [f"{SOURCE.name}#ImageID={mirror}"]
    for model, mirror, name, attr, provisional in portrait_labels():
        section = "famitsu" if mirror == 100038 else "portrait_matches"
        card = dict(name=name, attribute=attr, mirror=mirror, provisional=provisional)
        yield ("立绘暂称" if provisional else "同形态立绘"), None, model, card, [
            f"character_sources.json#/{section}/{mirror}"]
    for model, (base, row) in shiny_pairs().items():
        name, star, attr = base_fields(base)
        card = dict(name=name + "＋", attribute="炎氷嵐聖魔"[attr], pair=dict(row, source=base, name=name))
        if star or base in records():
            card["stars"] = star or 1
        source = row.get("mirror", model)
        yield "闪光配对", None, model, card, [f"shiny.csv#shiny={source}"]


PORTRAIT_SOURCE = SOURCE.with_name("character_reference_portraits.json")


@cache
def extra_portraits():
    """Reviewed texture matches outside CharaMaster. Names and inferred stats are provisional."""
    rows = json.loads(PORTRAIT_SOURCE.read_text(encoding="utf-8"), object_pairs_hook=unique)
    reserved = records().keys() | shiny_pairs().keys() | SAME_FORMS.keys() | OTHER_BASES.keys()
    reserved.update(model for model, *_ in portrait_labels())
    result = {}
    for raw, row in rows.items():
        model = int(raw)
        if (not 0 < model < 300000 or model in reserved or model in result
                or not row["name"].strip() or row["name"] not in row.get("nameOptions", [row["name"]])
                or not 0 <= row["rgbMaxMae"] < 3 or not 0 <= row["alphaMae"] < 1
                or row.get("stars") not in range(1, 8)
                or row.get("attribute") not in tuple("炎氷嵐聖魔")
                or not row.get("statsBasis") or row.get("starSource") not in (
                    "announcement", "portrait", "analogy", "template")
                or not (row.get("textKey") or row.get("provisional"))
                or {"number", "book_no", "model_id", "collection_no"} & row.keys()):
            raise ValueError(f"invalid supplementary portrait {raw}")
        if "referenceModel" in row:
            ref = records()[row["referenceModel"]]
            if (row["textKey"], row["name"]) != (ref["ID"], ref["Japanese"]):
                raise ValueError(f"inconsistent portrait reference {model}")
        result[model] = row
    return result


def evidence():
    for model, row in extra_portraits().items():
        links = [f"{PORTRAIT_SOURCE.name}#/{model}"]
        if "url" in row:
            links.append(row["url"])
        if "statsUrl" in row:
            links.append(row["statsUrl"])
        kind = "纪念版暂称" if row.get("provisional") else "纪念版配对"
        yield kind, None, model, row, links
    for model, row in records().items():
        card = dict(name=row["Japanese"], attribute="炎氷嵐聖魔"[int(row["Attribute"]) - 1],
                    stars=int(row["Rarity"]), referenceId=int(row["ID"]), referenceBook=int(row["BookNumber"]),
                    spImageId=int(row["SpImageID"]), seriesId=int(row["SeriesID"]))
        yield "纪念版立绘", None, model, card, [f"{SOURCE.name}#ImageID={model}"]
