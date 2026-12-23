"""Generate an isolated test catalog. No original server tuning or assignments are implied."""

import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import tempfile

from game import character_definitions
from database import definitions
from game import puzzle_rules


def simulate(index, stage):
    """Provisional values for base and three awakening grades."""
    if type(stage) is not int or stage not in range(4):
        raise ValueError("invalid awakening stage")
    param = puzzle_rules.skill_preset(index)
    rate = (1.1, 1.15, 1.2, 1.3)[stage]
    reduction = (0.9, 0.85, 0.8, 0.7)[stage]
    chance = (10, 15, 20, 30)[stage]
    count = (1, 1, 2, 3)[stage]
    for field, value in param.items():
        if value == 1.1:
            param[field] = rate
        elif value == 0.9:
            param[field] = reduction
        elif value == 0.1:
            param[field] = chance / 100
    if index in (11, 26, 68, 91):
        param["em_cnat_countup"] = count
    if index in (13, 17, 23, 28, 46, 68, 98):
        param.update(em_cnat_ci=chance, em_cnat_cf=chance / 100)
    elif index in (22, 43, 45, 47, 51, 52, 53):
        param.update(em_cnat_ci=50, em_cnat_cf=reduction if index in (43, 53) else rate)
    elif index in (39, 48, 49, 61, 65, 122):
        param.update(em_cnat_ci=1, em_cnat_cf=reduction)
    elif index in (59, 104, 105, 121):
        param.update(em_cnat_ci=count + 1, em_cnat_cf=rate)
    elif index in (25, 87, 108, 116, 126):
        param.update(em_cnat_ci=count, em_cnat_cf=rate)
    elif index in (40, 112, 113):
        param.update(em_cnat_ci=chance, em_cnat_cf=chance / 100)
    elif index in (73, 74, 106, 107):
        param["em_cnat_bossget"] = (1.5, 1.6, 1.7, 1.8)[stage]
    elif index in (19, 31, 41, 60, 63, 67, 71, 79, 82, 83, 85, 124):
        param.update(em_cnat_ci=1 if index == 19 else 3, em_cnat_countup=5,
                     em_cnat_cf=rate, em_cnat_bossget=1.5)
    elif index not in (24, 27, 34, 36, 44, 54, 55, 56, 57, 69, 92, 102, 109, 110, 111, 118):
        param["em_cnat_cf"] = rate
    return param


def _insert_simulated_skills(db, first, size):
    for stage in range(4):
        for index, name in enumerate(puzzle_rules.SKILL_NAMES):
            identifier = first + stage * size + index
            skill = dict(id=identifier, effect_id=identifier, name=name,
                         description=puzzle_rules.description(index))
            definitions.insert_skill_with_effect(db, skill, dict(
                id=identifier, param=simulate(index, stage)))


def generate(destination):
    """Publish only a complete validated copy. Never overwrite an existing database."""
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    with tempfile.TemporaryDirectory(dir=destination.parent) as folder:
        path = Path(folder) / "definitions.sqlite"
        definitions.initialize(path)
        with closing(sqlite3.connect(path)) as db, db:
            records, indexes = definitions.read_connection(db)
            size = len(puzzle_rules.SKILL_NAMES)
            first = 1 + max(row["id"] for rows in records[2:4] for row in rows)
            _insert_simulated_skills(db, first, size)
            for position, row in enumerate(sorted(records[1], key=lambda entry: entry["id"])):
                base = first + position % size
                other = first + (position + 37) % size
                db.execute("""UPDATE character_parameters SET skill_1=?, skill_2=?, skill_3=?, skill_4=?
                           WHERE id=?""",
                           (base, other + size, other + 2 * size, other + 3 * size, row["id"]))
            updated, indexes = definitions.read_connection(db)
            catalog = character_definitions.parse(*updated, indexes=indexes)
        os.link(path, destination)
        return len(catalog)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    print("Simulated characters:", generate(parser.parse_args().destination))
