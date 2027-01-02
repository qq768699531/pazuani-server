"""Publish the reviewed seed into empty MySQL definition tables."""

import json
from collections import Counter
from pathlib import Path

from sqlalchemy import inspect, select

from game.evolution_materials import BY_NAME, PLUS_MATERIALS, SPECIAL_MATERIALS
from database.mysql_store import PRIMARY
from database.rows import Definition
from database.tables import GiftMaterials, MODELS
from tools import build_character_rules, initial_data, training_balance
from tools.character_data import event_cards, level_balance, skill_balance, skill_effect_fit, stat_balance, video_923


# 武将初始值取[同形态资料](character_data/character_sources.json)，缺失的成长端点沿用项目配置。
# 属性另核对[纪念版记录](character_data/character_reference.csv)与[配对](character_data/shiny.csv)。
# 明确无技能的形态用「なし」，原包 v63000 以 em_geo=0 和未定能力类型表示无技能。
# v63000 ARM64 的 AwakeParam (0x6D6AFC) 清零 sp_up。BattleSlot.getDf (0x6D7A40)
# 会叠加防御成长，敌方防御、回合与击破奖励由关卡提供，不从玩家卡片继承。
SEED = Path(__file__).with_name("seed.json")
TABLES = {name for name, model in MODELS.items() if issubclass(model, Definition)}
PLAYER_TABLES = MODELS.keys() - TABLES
CHARACTER_RULES = {"character_appearances", "battle_profiles", "evolution_routes", "evolution_recipes"}
GAME_RULES = {"normal_campaign", "awakening_rules", "quest_map_override"}


def seed_data():
    data = json.loads(SEED.read_bytes())
    if data.keys() != TABLES:
        raise ValueError("unexpected seed tables")
    build_character_rules.complete_recipes(data)
    training_balance.initialize(data)
    stat_balance.initialize(data)
    level_balance.initialize(data)
    video_923.initialize(data)
    previous = {r[0]: r[1:] for r in data['character_skills']['rows']}
    skill_balance.initialize(data)
    skill_effect_fit.initialize(data)
    skill_balance.mark_generated(data, previous)
    event_cards.initialize(data)
    return data


def initialize(pool):
    initialize_schema(pool)
    initial_data.initialize(pool)


def initial_rows():
    return [(key, category, icon, price, orbs, name, description)
            for name, (key, icon, category, price, orbs, description) in (BY_NAME | PLUS_MATERIALS | SPECIAL_MATERIALS).items()]


def initialize_schema(pool):
    """仅空库或已建好玩家表的库需要导入。再次执行只校验已有完整库。"""
    if pool.database not in (PRIMARY, "pazuani_test"):
        raise ValueError("unexpected initialization target")
    with pool.connection() as db:
        engines = pool.inspect_tables(db)
    if not engines:
        _import_tables(pool, TABLES, True, create_players=True)
    elif engines.keys() == PLAYER_TABLES and set(engines.values()) == {"InnoDB"}:
        import_catalog(pool)
    pool.verify()


def import_catalog(pool, *, check_only=False):
    return _import_tables(pool, TABLES, not check_only)


def import_game_rules(pool, missing):
    """整组建表，拒绝覆盖已有定义或接续未完成的导入。"""
    if missing not in (GAME_RULES, GAME_RULES | CHARACTER_RULES):
        raise ValueError("expected a complete group of missing game rule tables")
    return _import_tables(pool, missing, True)


def _import_tables(pool, tables, initialize, *, create_players=False):
    source = seed_data()
    data = {}
    for name in sorted(tables):
        model = MODELS[name]
        entry = source[name]
        if entry["columns"] is not None and tuple(entry["columns"]) != model.columns():
            raise ValueError(f"definition column mismatch in {name}")
        data[name] = [model(*row) for row in entry["rows"]]

    with pool.engine.begin() as conn:
        existing = set(inspect(conn).get_table_names())
        if initialize:
            if existing & tables:
                raise ValueError("existing definitions")
            # MySQL 建表会隐式提交。先建完所有表，再在同一事务中写入并回读整组数据。
            names = sorted(tables | PLAYER_TABLES) if create_players else data
            Definition.metadata.create_all(conn, tables=[MODELS[name].__table__ for name in names],
                                           checkfirst=False)
            if create_players:
                conn.execute(GiftMaterials.__table__.insert(),
                             [GiftMaterials(*row).record() for row in initial_rows()])
        elif not tables <= existing:
            raise ValueError("incomplete definition tables")
        for name, rows in data.items():
            target = MODELS[name].__table__
            if initialize and rows:
                conn.execute(target.insert(), [row.record() for row in rows])
            if Counter(row.values() for row in rows) != Counter(conn.execute(select(target))):
                raise ValueError(f"definition mismatch in {name}")
    return {name: len(rows) for name, rows in data.items()}
