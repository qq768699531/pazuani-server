"""One local writer, one MySQL 8 recovery copy. Run outside the game process."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import time

import pymysql
from pymysql.constants import CLIENT


def connect(path, cloud):
    cfg = json.loads((path / "mysql.json").read_text(encoding="utf-8-sig"))
    secure = {}
    if cloud:
        secure.update(ssl_ca=str(path / "mysql-ca.pem"), ssl_verify_cert=True,
                      ssl_verify_identity=True)
    elif cfg["host"] != "127.0.0.1":
        raise ValueError("expected loopback source")
    db = pymysql.connect(host=cfg["host"], user=cfg["user"], port=cfg.get("port", 3306),
                         password=(path / "mysql-password.txt").read_text().rstrip(),
                         database="pazuani", charset="utf8mb4", client_flag=CLIENT.MULTI_STATEMENTS,
                         connect_timeout=8, read_timeout=90, write_timeout=60, **secure)
    with db.cursor() as c:
        c.execute("SET time_zone='+00:00', transaction_isolation='REPEATABLE-READ', "
                  "sql_mode='STRICT_ALL_TABLES,NO_AUTO_VALUE_ON_ZERO'")
    return db


def quote(name):
    return "`" + name.replace("`", "``") + "`"


def batch(c, commands):
    if commands:
        c.execute(";".join(commands))
        for index in range(len(commands)):
            if index and not c.nextset():
                raise RuntimeError("missing SQL result")
            yield c.fetchall()


def schema(c):
    c.execute("SELECT table_name,engine FROM information_schema.tables "
              "WHERE table_schema=database() ORDER BY table_name")
    tables = {}
    for name, engine in c.fetchall():
        if engine != "InnoDB":
            raise ValueError("unsupported engine " + name)
        tables[name] = None
    for name, result in zip(tables, batch(c, ["SHOW CREATE TABLE " + quote(t) for t in tables])):
        ddl = result[0][1]
        columns = re.findall(r"^  `([^`]+)` ", ddl, re.M)
        pk = re.search(r"^  PRIMARY KEY \(([^)]+)\)", ddl, re.M)
        if not pk or not columns:
            raise ValueError("unsupported schema " + name)
        keys = tuple(columns.index(k) for k in re.findall(r"`([^`]+)`", pk[1]))
        if not keys:
            raise ValueError("missing primary key " + name)
        tables[name] = (ddl, columns, keys)
    return tables


def digest(value):
    return hashlib.sha256(repr(value).encode()).hexdigest()


def structure(tables):
    def canonical(ddl):
        # MySQL 8.0.46 prints the charset even if implied by the collation.
        ddl = re.sub(r" CHARACTER SET (\w+) COLLATE \1_", r" COLLATE \1_", ddl)
        return re.sub(r" AUTO_INCREMENT=\d+", "", ddl)
    return {t: digest(canonical(v[0])) for t, v in tables.items()}


def snapshot(c, tables):
    rows = {}
    commands = ["SELECT " + ",".join(map(quote, cols)) + " FROM " + quote(t)
                for t, (_, cols, _) in tables.items()]
    for t, result in zip(tables, batch(c, commands)):
        keys = tables[t][2]
        rows[t] = {tuple(row[i] for i in keys): row for row in result}
        if len(rows[t]) != len(result):
            raise ValueError("nonunique keys " + t)
    return rows


def fingerprints(rows):
    return {t: digest(sorted(data.items())) for t, data in rows.items()}


def apply(c, tables, before, after):
    # Both snapshots include every affected FK relationship, including cascades.
    # Delete replaced rows first so swaps of unique keys are safe.
    c.execute("SET FOREIGN_KEY_CHECKS=0")
    changes = {}
    for name, data in after.items():
        ddl, cols, keys = tables[name]
        old = before[name]
        remove = [k for k in old if old[k] != data.get(k)]
        add = [v for k, v in data.items() if old.get(k) != v]
        if not remove and not add:
            continue
        changes[name] = (len(remove), len(add))
        target = quote(name)
        for i in range(0, len(remove), 500):
            part = remove[i:i+500]
            fields = ",".join(quote(cols[j]) for j in keys)
            marks = "(" + ",".join(["%s"] * len(keys)) + ")"
            c.execute(f"DELETE FROM {target} WHERE ({fields}) IN (" +
                      ",".join([marks] * len(part)) + ")", [x for key in part for x in key])
        if add:
            generated = set(re.findall(r"^  `([^`]+)` .* GENERATED ALWAYS ", ddl, re.M))
            writable = [i for i, col in enumerate(cols) if col not in generated]
            fields = ",".join(quote(cols[i]) for i in writable)
            marks = ",".join(["%s"] * len(writable))
            c.executemany(f"INSERT INTO {target} ({fields}) VALUES ({marks})",
                          [tuple(row[i] for i in writable) for row in add])
    c.execute("SET FOREIGN_KEY_CHECKS=1")
    if fingerprints(snapshot(c, tables)) != fingerprints(after):
        raise RuntimeError("transaction verification failed")
    return changes


def position(c):
    c.execute("SELECT @@server_uuid,VERSION(),@@log_bin")
    identity, version, enabled = c.fetchone()
    if not enabled:
        raise RuntimeError("local binlog disabled")
    c.execute("SHOW MASTER STATUS" if version.startswith("8.0.") else "SHOW BINARY LOG STATUS")
    return [identity, *c.fetchone()[:2]]


def save(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


# 仅首次从云端引入数据。clone 期间旧主可写，finalize 前停止所有写入，verify 通过后再开放本机主库。
def clone(local, remote, path):
    if path.exists():
        raise RuntimeError("already initialized")
    with local.cursor() as dst, remote.cursor() as src:
        existing = schema(dst)
        if existing and any(snapshot(dst, existing).values()):
            raise RuntimeError("clone requires empty database")
        src.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        tables = schema(src)
        if not tables:
            raise RuntimeError("empty source")
        data = snapshot(src, tables)
        dst.execute("SET FOREIGN_KEY_CHECKS=0")
        if not existing:
            for ddl, _, _ in tables.values():
                dst.execute(ddl)
        if structure(schema(dst)) != structure(tables):
            raise RuntimeError("cloned schema differs")
        apply(dst, tables, {t: {} for t in tables}, data)
        local.commit()
        save(path, dict(position=position(dst), schema=structure(tables), hashes=fingerprints(data),
                        staging=True))
        print("cloned", len(tables), "tables", sum(map(len, data.values())), "rows")


def finalize(local, remote, path):
    """Only during migration, with both application writers stopped."""
    state = json.loads(path.read_text())
    if not state.get("staging"):
        raise RuntimeError("already promoted")
    with local.cursor() as dst, remote.cursor() as src:
        src.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        tables = schema(src)
        if structure(tables) != state["schema"] or structure(schema(dst)) != state["schema"]:
            raise RuntimeError("schema drift")
        before = snapshot(dst, tables)
        if fingerprints(before) != state["hashes"]:
            raise RuntimeError("staging copy changed")
        data = snapshot(src, tables)
        changes = apply(dst, tables, before, data)
        local.commit()
        save(path, dict(position=position(dst), schema=state["schema"], hashes=fingerprints(data)))
        print("promoted", len(tables), "tables", len(changes), "updated")


# 维护期停止两端写入和同步服务。先 sync、verify，再两端执行相同 DDL，核对业务数据后 rebaseline、verify。
# 先恢复同步再放行写入。任何失败保持停写，勿删状态文件或手工推进位点。
def rebaseline(local, cloud, path):
    """Adopt a planned schema change only after a full read-only comparison."""
    state = json.loads(path.read_text())
    if state.get("staging") or "pending" in state:
        raise RuntimeError("cannot rebaseline staging or pending state")
    if not state["schema"] or state["schema"].keys() != state["hashes"].keys():
        raise RuntimeError("invalid previous mirror state")
    with local.cursor() as c:
        mark = position(c)
        if mark[0] != state["position"][0]:
            raise RuntimeError("local server changed")
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        try:
            tables = schema(c)
            if not tables:
                raise RuntimeError("empty source schema")
            expected = structure(tables)
            rows = snapshot(c, tables)
            hashes = fingerprints(rows)
            with closing(cloud()) as remote, remote.cursor() as r:
                r.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
                replica = schema(r)
                if structure(replica) != expected:
                    raise RuntimeError("cloud schema drift")
                if fingerprints(snapshot(r, replica)) != hashes:
                    raise RuntimeError("replica mismatch")
        finally:
            local.rollback()
        if position(c) != mark:
            raise RuntimeError("local binlog position changed during verification")
    save(path, dict(position=mark, schema=expected, hashes=hashes))
    print("rebaselined", len(tables), "tables", sum(map(len, rows.values())), "rows")


# 复制最终行状态，删除也会传播。故障时隔离原主与同步进程，确认最后成功点再恢复。
# 未同步写入可能丢失，文件、凭据和独立备份不在副本内。全量核验须停写。
def sync(local, cloud, path, mode):
    state = json.loads(path.read_text())
    if state.get("staging") and mode != "verify":
        raise RuntimeError("staging copy cannot publish")
    with local.cursor() as c:
        # Read the watermark BEFORE the snapshot. Concurrent commits are revisited.
        mark = position(c)
        if mark[0] != state["position"][0]:
            raise RuntimeError("local server changed")
        if mode == "sync" and mark == state["position"] and "pending" not in state:
            return
        c.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        tables = schema(c)
        if structure(tables) != state["schema"]:
            raise RuntimeError("local schema drift")
        data = snapshot(c, tables)
        local.rollback()
    hashes = fingerprints(data)
    dirty = {t: v for t, v in tables.items() if mode != "sync" or
             hashes[t] != state["hashes"][t] or t in state.get("pending", {})}
    if dirty:
        with closing(cloud()) as remote, remote.cursor() as r:
            r.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT")
            if structure(schema(r)) != state["schema"]:
                raise RuntimeError("cloud schema drift")
            old = snapshot(r, dirty)
            seen = fingerprints(old)
            if mode == "verify":
                if seen != hashes:
                    raise RuntimeError("replica mismatch")
                print("verified", len(tables), "tables", sum(map(len, data.values())), "rows")
                return
            for t, value in seen.items():
                if value not in (state["hashes"][t], state.get("pending", {}).get(t)):
                    raise RuntimeError("unexpected cloud change " + t)
            # Preserve both possible outcomes of an interrupted COMMIT.
            save(path, dict(state, hashes={**state["hashes"], **seen},
                            pending={t: hashes[t] for t in dirty}))
            changes = apply(r, dirty, old, {t: data[t] for t in dirty})
            remote.commit()
            print("committed", len(changes), "tables", sum(a+b for a,b in changes.values()),
                  "row operations", flush=True)
    save(path, dict(position=mark, schema=state["schema"], hashes=hashes))


def main():
    import fcntl
    parser = argparse.ArgumentParser(description=__doc__, epilog="首次切换用 clone，停写后 finalize、verify。日常同步用 run。")
    parser.add_argument("mode", choices=["clone", "finalize", "verify", "sync", "run", "rebaseline"])
    parser.add_argument("root", type=Path, help="同步专用私有目录，source 和 cloud 分别配置连接，云端须提供 CA")
    args = parser.parse_args()
    path = args.root / "state.json"
    def cloud():
        return connect(args.root / "cloud", True)
    with (args.root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(connect(args.root / "source", False)) as local:
            if args.mode in ("clone", "finalize"):
                with closing(cloud()) as remote:
                    (clone if args.mode == "clone" else finalize)(local, remote, path)
            elif args.mode == "rebaseline":
                rebaseline(local, cloud, path)
            elif args.mode == "run":
                while True:
                    sync(local, cloud, path, "sync")
                    time.sleep(5)
            else:
                sync(local, cloud, path, args.mode)


if __name__ == "__main__":
    try:
        main()
    except pymysql.MySQLError as exc:
        # SQL errors may include private row contents.
        raise SystemExit(f"MySQL failure {exc.args[0]}") from None
