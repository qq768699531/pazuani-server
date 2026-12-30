"""核对玩法定义。python -m tools.build_game_rules --write 更新数据库种子。"""

import argparse
import json

from database.mysql_definitions import SEED
from tools import build_character_rules, campaign_data, story_data
from tools.character_data import story_actors


def tables():
    actors = [[key, campaign_data.encode(value)] for key, value in story_actors.ACTORS.items()]
    parts = [[key, i, campaign_data.encode(value)] for i, (key, value) in enumerate(story_data.SEQUENCE.items())]
    return {
        **build_character_rules.tables(),
        **campaign_data.tables(),
        "story_actors": {"columns": None, "rows": actors},
        "story_schedule": {"columns": None, "rows": parts},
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
        raise SystemExit("玩法规则与数据库种子不一致")
    for name, entry in rules.items():
        print(name, len(entry["rows"]))


if __name__ == "__main__":
    main()
