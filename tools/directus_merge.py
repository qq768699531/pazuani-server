"""Directus 12.8 one-time copy. Stop Studio before applying. Never replace existing tables."""
import argparse
from contextlib import closing
from pathlib import Path
import re

from database.mysql_store import Pool, TABLES
from directus_items import configure

SOURCE = "pazuani-wiki"
ROLES = {"游戏管理员", "资料编辑"}


def inspect_source(cursor):
    cursor.execute("SELECT table_name,engine FROM information_schema.tables WHERE table_schema=%s", (SOURCE,))
    tables = dict(cursor.fetchall())
    if len(tables) != 33 or any(not re.fullmatch("directus_[a-z_]+", name) or engine != "InnoDB"
                                for name, engine in tables.items()):
        raise ValueError("unexpected Directus source")
    cursor.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=DATABASE()")
    if {name for name, in cursor} != TABLES:
        raise ValueError("target must contain exactly the existing game tables")
    cursor.execute("""SELECT r.name,p.id FROM `pazuani-wiki`.directus_roles r
        JOIN `pazuani-wiki`.directus_access a ON a.role=r.id
        JOIN `pazuani-wiki`.directus_policies p ON p.id=a.policy
        WHERE p.app_access=1 AND p.admin_access=0 AND p.name=r.name""")
    policies = [policy for name, policy in cursor if name in ROLES]
    if len(set(policies)) != 2:
        raise ValueError("expected both game roles")
    cursor.execute("""SELECT policy,COUNT(*) FROM `pazuani-wiki`.directus_access
                      WHERE policy IN (%s,%s) GROUP BY policy""", policies)
    if any(count != 1 for _, count in cursor):
        raise ValueError("unexpected shared policy")
    ddl = {}
    for name in sorted(tables):
        cursor.execute(f"SHOW CREATE TABLE `pazuani-wiki`.`{name}`")
        statement = cursor.fetchone()[1]
        if not statement.startswith(f"CREATE TABLE `{name}` (") or "pazuani-wiki" in statement:
            raise ValueError("unexpected source definition")
        ddl[name] = statement
    return ddl, policies


def copy_studio(db, *, apply=False):
    with db.cursor() as cur:
        cur.execute("SET SESSION explicit_defaults_for_timestamp=ON")
        ddl, policies = inspect_source(cur)
        if not apply:
            return
        # MySQL CREATE LIKE discards foreign keys. Recreate the original definitions,
        # including circular references, within this session only.
        cur.execute("SET SESSION foreign_key_checks=0")
        try:
            for statement in ddl.values():
                cur.execute(statement)
            cur.execute("""SELECT COUNT(*) FROM information_schema.referential_constraints
                WHERE constraint_schema=DATABASE() AND unique_constraint_schema=DATABASE()
                AND table_name LIKE 'directus%'""")
            actual = cur.fetchone()[0]
            cur.execute("""SELECT COUNT(*) FROM information_schema.referential_constraints
                WHERE constraint_schema='pazuani-wiki'""")
            if actual != cur.fetchone()[0]:
                raise ValueError("foreign key count mismatch")
            for name in ddl:
                cur.execute(f"INSERT INTO `{name}` SELECT * FROM `pazuani-wiki`.`{name}`")
                copied = cur.rowcount
                cur.execute(f"SELECT COUNT(*) FROM `pazuani-wiki`.`{name}`")
                if copied != cur.fetchone()[0]:
                    raise ValueError(f"row count mismatch for {name}")
        finally:
            cur.execute("SET SESSION foreign_key_checks=1")
        configure(cur, policies)
        db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with closing(Pool.from_runtime(args.runtime)) as pool, pool.lease() as db:
        copy_studio(db, apply=args.apply)
    print("Directus copy committed" if args.apply else "Directus preflight OK")
