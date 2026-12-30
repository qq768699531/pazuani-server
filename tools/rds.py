"""Provision the player and definition schema and copy it only to an empty destination."""
import argparse
from contextlib import closing
from pathlib import Path

from database import mysql_definitions
from database.mysql_store import Pool, PRIMARY, BACKUP, TABLES, PLAYER_TABLES, MYSQL, game_tables, directus_table


def copy_empty(pool, *, restore=False):
    source, target = (BACKUP, PRIMARY) if restore else (PRIMARY, BACKUP)
    with pool.lease() as db, db.cursor() as cur:
        cur.execute("SELECT schema_name FROM information_schema.schemata WHERE schema_name IN (%s,%s)",
                    (source, target))
        if {row[0] for row in cur} != {source, target}:
            raise ValueError("source and destination databases must exist")
        cur.execute("SELECT table_schema,table_name,engine FROM information_schema.tables "
                    "WHERE table_schema IN (%s,%s)", (source, target))
        tables = set()
        for schema, name, engine in cur:
            if schema == PRIMARY and directus_table(name):
                continue
            if schema == target:
                raise ValueError("destination must be empty")
            if engine != "InnoDB":
                raise ValueError("expected InnoDB")
            tables.add(name)
        if tables != TABLES:
            raise ValueError("incomplete source schema")
        # Copy table definitions before the transaction. DDL commits implicitly.
        for name in sorted(TABLES):
            cur.execute(f"CREATE TABLE `{target}`.`pending_{name}` LIKE `{source}`.`{name}`")
        cur.execute("SET SESSION information_schema_stats_expiry=0")
        cur.execute("SELECT table_name,auto_increment FROM information_schema.tables "
                    "WHERE table_schema=%s AND auto_increment IS NOT NULL", (source,))
        for name, counter in cur.fetchall():
            if name in TABLES:
                cur.execute(f"ALTER TABLE `{target}`.`pending_{name}` AUTO_INCREMENT=%s", (counter,))
        db.commit()
        # The operator stops writers first. One transaction publishes all rows.
        for name in sorted(TABLES):
            cur.execute(f"INSERT INTO `{target}`.`pending_{name}` SELECT * FROM `{source}`.`{name}`")
            copied = cur.rowcount
            cur.execute(f"SELECT COUNT(*) FROM `{source}`.`{name}`")
            if copied != cur.fetchone()[0]:
                raise ValueError("copy count mismatch")
        db.commit()
        # Only publish a complete copy. A failed copy cannot pass the startup check.
        cur.execute("RENAME TABLE " + ", ".join(
            f"`{target}`.`pending_{name}` TO `{target}`.`{name}`" for name in sorted(TABLES)))


def add_boss_offer(pool):
    """Only provision the empty offer table on a verified primary schema."""
    with pool.lease() as db, db.cursor() as cur:
        cur.execute("SELECT DATABASE(), VERSION()")
        name, version = cur.fetchone()
        if name != PRIMARY or not version.startswith("8."):
            raise ValueError("unexpected MySQL instance")
        cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
        tables = game_tables(cur.fetchall())
        if set(tables) not in (TABLES, TABLES - {"boss_offer"}, PLAYER_TABLES, PLAYER_TABLES - {"boss_offer"}) or set(tables.values()) != {"InnoDB"}:
            raise ValueError("unexpected player schema")
        if "boss_offer" not in tables:
            cur.execute(MYSQL["create_boss_offer"])
        cur.execute("SELECT column_name,data_type FROM information_schema.columns "
                    "WHERE table_schema=DATABASE() AND table_name='boss_offer' ORDER BY ordinal_position")
        if list(cur.fetchall()) != [("id", "int"), ("price", "int"), ("stock", "int")]:
            raise ValueError("unexpected boss_offer columns")
    if set(tables) | {"boss_offer"} == TABLES:
        pool.verify()


def install_character_rules(pool):
    # 按 mysql_mirror.rebaseline 的停写流程单独安装定义，程序发布不写数据库。
    with pool.lease() as db, db.cursor() as cur:
        cur.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=DATABASE()")
        tables = game_tables(cur.fetchall())
        if set(tables) != TABLES - mysql_definitions.CHARACTER_RULES or set(tables.values()) != {"InnoDB"}:
            raise ValueError("expected a complete schema without the four character rule tables")
    mysql_definitions.import_character_rules(pool)
    pool.verify()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "compare", "initialize", "backup", "restore",
                                           "add-boss-offer", "install-character-rules"))
    parser.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[1] / "runtime")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool:
        if args.action == "compare":
            pool.verify()
            counts = mysql_definitions.import_catalog(pool, check_only=True)
            print(f"Verified {sum(counts.values())} rows in {len(counts)} definition tables")
        elif args.action == "install-character-rules":
            install_character_rules(pool)
        elif args.action == "add-boss-offer":
            add_boss_offer(pool)
        elif args.action in ("backup", "restore"):
            copy_empty(pool, restore=args.action == "restore")
        else:
            pool.verify(initialize=args.action == "initialize")
        if args.action == "add-boss-offer":
            print("boss_offer OK")
        else:
            print(f"{args.action} OK ({len(TABLES)} tables)")


if __name__ == "__main__":
    main()
