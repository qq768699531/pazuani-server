"""Provision the player and definition schema and copy it only to an empty destination."""
import argparse
from contextlib import closing
from pathlib import Path

from sqlalchemy import DDL, MetaData, column, func, inspect, select, table

from database import tables as models
from database.mysql_store import MySQLDatabase, Pool, PRIMARY, TABLES, directus_table
from game import character_definitions, evolution_materials, gifts
from tools import mysql_definitions

BACKUP = "pazuani-backup"


def copy_empty(pool, *, restore=False):
    source, target = (BACKUP, PRIMARY) if restore else (PRIMARY, BACKUP)
    with pool.engine.begin() as conn:
        if not {source, target} <= set(inspect(conn).get_schema_names()):
            raise ValueError("source and destination databases must exist")
        conn.exec_driver_sql("SET SESSION information_schema_stats_expiry=0")
        info = table("tables", column("table_schema"), column("table_name"), column("engine"),
                     column("auto_increment"), schema="information_schema").c
        counters = {}
        for schema, name, engine, counter in conn.execute(
                select(info.table_schema, info.table_name, info.engine, info.auto_increment)
                .where(info.table_schema.in_([source, target]))):
            if schema == PRIMARY and directus_table(name):
                continue
            if schema == target:
                raise ValueError("destination must be empty")
            if engine != "InnoDB":
                raise ValueError("expected InnoDB")
            counters[name] = counter
        if counters.keys() != TABLES:
            raise ValueError("incomplete source schema")

        # 停写后复制。LIKE 保留 Directus 虚拟列，行数据只复制模型字段。
        metadata = MetaData()
        pairs = []
        for name in sorted(TABLES):
            model = models.MODELS[name].__table__
            src = model.to_metadata(metadata, schema=source)
            dst = model.to_metadata(metadata, schema=target)
            pairs.append((src, dst))
            quoted = conn.dialect.identifier_preparer.format_table(src)
            conn.execute(DDL("CREATE TABLE %(fullname)s LIKE %(source)s", context={"source": quoted}).against(dst))
            if counters[name] is not None:
                conn.execute(DDL("ALTER TABLE %(fullname)s AUTO_INCREMENT=%(counter)d",
                                 context={"counter": counters[name]}).against(dst))
        # MySQL 的 DDL 隐式提交。所有写入和计数核对放在建表之后。
        for src, dst in pairs:
            copied = conn.execute(dst.insert().from_select(list(dst.c), select(src))).rowcount
            if copied != conn.scalar(select(func.count()).select_from(src)):
                raise ValueError("copy count mismatch")


def add_boss_offer(pool):
    if pool.database != PRIMARY:
        raise ValueError("unexpected MySQL instance")
    with pool.connection() as db:
        tables = pool.inspect_tables(db)
    offer = models.BossOffer.__table__
    players = mysql_definitions.PLAYER_TABLES
    expected = (TABLES, TABLES - {offer.name}, players, players - {offer.name})
    if set(tables) not in expected or set(tables.values()) != {"InnoDB"}:
        raise ValueError("unexpected player schema")
    if offer.name not in tables:
        offer.create(pool.engine)
    actual = inspect(pool.engine).get_columns(offer.name)
    if [(col["name"], col["type"].compile(dialect=pool.engine.dialect)) for col in actual] != [
            (col.name, col.type.compile(dialect=pool.engine.dialect)) for col in offer.c]:
        raise ValueError("unexpected boss_offer columns")
    if set(tables) | {offer.name} == TABLES:
        pool.verify()


def install_game_rules(pool):
    # 按 mysql_mirror.rebaseline 的停写流程单独安装定义，程序发布不写数据库。
    with pool.connection() as db:
        tables = pool.inspect_tables(db)
    if not tables.keys() <= TABLES or set(tables.values()) != {"InnoDB"}:
        raise ValueError("unexpected game schema")
    mysql_definitions.import_game_rules(pool, TABLES - tables.keys())
    pool.verify()


def install_dragon_orbs(db):
    """只补缺失的普通属性龙玉；已有编号或名称指向其他素材时停止，沿用礼包发布的版本和库存校验。"""
    catalog = character_definitions.load(db)
    version, _, campaigns, materials = gifts.configuration(db, catalog)
    added = []
    for values in mysql_definitions.initial_rows():
        row = models.GiftMaterials(*values)
        if row.name not in evolution_materials.ATTRIBUTE_ORBS:
            continue
        matches = [m for m in materials if m["id"] == row.id or m["name"] == row.name]
        if matches:
            if [(m["id"], m["name"], m["icon"]) for m in matches] != [(row.id, row.name, row.icon)]:
                raise ValueError(f"进化素材 {row.id} 与已有龙玉定义冲突")
            continue
        materials.append(row.record())
        added.append(row.id)
    if added:
        gifts.configuration(db, catalog, dict(expected=version, rows=campaigns, materials=materials))
    return added


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "compare", "initialize", "backup", "restore",
                                           "add-boss-offer", "install-game-rules", "install-dragon-orbs",
                                           "repair-silver"))
    parser.add_argument("--expected", help="repair-silver 默认只读预览，传入预览的 revision 提交银池修正")
    parser.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[1] / "runtime")
    args = parser.parse_args()
    if args.expected is not None and args.action != "repair-silver":
        parser.error("--expected 仅适用于 repair-silver")
    with closing(Pool.from_runtime(args.runtime)) as pool:
        if args.action == "compare":
            pool.verify()
            counts = mysql_definitions.import_catalog(pool, check_only=True)
            print(f"Verified {sum(counts.values())} rows in {len(counts)} definition tables")
        elif args.action == "install-game-rules":
            install_game_rules(pool)
        elif args.action == "install-dragon-orbs":
            pool.verify()
            print("Added dragon orbs:", install_dragon_orbs(MySQLDatabase(pool, args.runtime, args.runtime)))
        elif args.action == "repair-silver":
            from tools.pool_expansion import repair_silver
            pool.verify()
            result = repair_silver(MySQLDatabase(pool, args.runtime, args.runtime), expected=args.expected)
            print("Preview:" if args.expected is None else "Applied:", result)
        elif args.action == "add-boss-offer":
            add_boss_offer(pool)
        elif args.action in ("backup", "restore"):
            copy_empty(pool, restore=args.action == "restore")
        elif args.action == "initialize":
            mysql_definitions.initialize(pool)
        else:
            pool.verify()
        if args.action == "add-boss-offer":
            print("boss_offer OK")
        else:
            print(f"{args.action} OK ({len(TABLES)} tables)")


if __name__ == "__main__":
    main()
