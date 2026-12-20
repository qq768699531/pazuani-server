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


def evidence():
    for model, row in records().items():
        card = dict(name=row["Japanese"], attribute="炎氷嵐聖魔"[int(row["Attribute"]) - 1],
                    stars=int(row["Rarity"]), moffaniId=int(row["ID"]), moffaniBook=int(row["BookNumber"]),
                    spImageId=int(row["SpImageID"]), seriesId=int(row["SeriesID"]))
        yield "纪念版立绘", None, model, card, [f"moffani.csv#ImageID={model}"]
