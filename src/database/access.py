"""SQLAlchemy Core 与现有 PyMySQL 事务共用连接。缓存语句结构，不缓存数据。"""

from functools import cache, lru_cache

from sqlalchemy import bindparam, delete, literal_column, select, update
from sqlalchemy.dialects import mysql

from .rows import Row, SequenceNumber


_DIALECT = mysql.dialect(paramstyle="qmark")


def compile_query(statement, lock):
    if statement.is_select:
        if lock == "update":
            statement = statement.with_for_update()
        elif lock == "share":
            statement = statement.suffix_with("FOR SHARE")
    return statement.compile(dialect=_DIALECT, compile_kwargs={"render_postcompile": True})


@lru_cache(maxsize=256)
def locked_select(query, lock):
    # 复杂查询保留原有占位符和执行计划，锁和模型查询使用同一套 MySQL 编译规则。
    if not lock or query.rstrip().upper().endswith("FOR UPDATE"):
        return query
    body = query.lstrip()[len("SELECT"):].lstrip()
    return str(compile_query(select(literal_column(body)), lock)).rstrip()


@lru_cache(maxsize=512)
def _select(model, columns, filters, order, lock):
    table = model.__table__
    stmt = select(*columns) if columns else select(table)
    for name in filters:
        stmt = stmt.where(table.c[name] == bindparam(name))
    return str(compile_query(stmt.order_by(*order), lock)).rstrip()


@cache
def _write(model, operation, filters=(), changes=()):
    table = model.__table__
    if operation in ("insert", "sync", "ignore"):
        stmt = mysql.insert(table)
        if operation == "sync":
            columns = [c for c in table.columns if not c.primary_key and not isinstance(c.type, SequenceNumber)]
            if changes:
                columns = [c for c in columns if c.name in changes]
                if len(columns) != len(changes):
                    raise ValueError("invalid sync columns")
            stmt = stmt.on_duplicate_key_update({c.name: stmt.inserted[c.name] for c in columns})
        elif operation == "ignore":
            stmt = stmt.prefix_with("IGNORE")
    else:
        if operation == "update":
            stmt = update(table).values({name: bindparam(name) for name in changes})
        else:
            stmt = delete(table)
        for name in filters:
            stmt = stmt.where(table.c[name] == bindparam("where_" + name))
    return compile_query(stmt, None)


class ReadAccess:
    def mappings(self, statement):
        keys = statement.selected_columns.keys()
        return (dict(zip(keys, row, strict=True)) for row in self.execute(statement))

    def fetch(self, model, *columns, order_by=(), **filters):
        query = _select(model, columns, tuple(filters), tuple(order_by), self.lock)
        return self._query(query, tuple(filters.values()))

    def exists(self, model, **filters):
        key = next(iter(model.__table__.primary_key.columns))
        return self.fetch(model, key, **filters).fetchone() is not None

    def find(self, model, *, order_by=(), **filters):
        return model.rows(self.fetch(model, order_by=order_by, **filters))

    def get(self, model, **filters):
        return model.one(self.fetch(model, **filters))


class WriteAccess(ReadAccess):
    def add(self, row: Row, *, ignore=False):
        return self._query(str(_write(type(row), "ignore" if ignore else "insert")), row.values())

    def add_all(self, rows, *, ignore=False):
        return self._batch(rows, "ignore" if ignore else "insert")

    def sync(self, *rows, only=()):
        """按唯一键批量新增或更新，未传入的行保持原值。"""
        return self._batch(rows, "sync", tuple(column.key for column in only))

    def _batch(self, rows, operation, changes=()):
        rows = list(rows)
        if not rows:
            return
        model = type(rows[0])
        if any(type(row) is not model for row in rows):
            raise TypeError("expected rows of one table")
        return self._query(str(_write(model, operation, changes=changes)), rows, many=True)

    def replace_all(self, model, rows):
        """在当前事务内整表同步，包括清空已删除的定义。"""
        rows = list(rows)
        if any(type(row) is not model for row in rows):
            raise TypeError("unexpected table")
        self._query(str(_write(model, "delete")))
        self.add_all(rows)

    def remove(self, model, **filters):
        if not filters:
            raise ValueError("missing deletion filter")
        stmt = _write(model, "delete", tuple(filters))
        return self._query(str(stmt), tuple(filters.values()))

    def change_many(self, model, columns, rows):
        """按主键批量更新。每行先给出要改的字段，再给出主键。"""
        keys = tuple(model.__table__.primary_key.columns.keys())
        changes = tuple(column.key for column in columns)
        stmt = _write(model, "update", keys, changes)
        names = changes + tuple("where_" + key for key in keys)
        order = [names.index(name) for name in stmt.positiontup]
        return self._query(str(stmt), [tuple(row[i] for i in order) for row in rows], many=True)

    def change(self, model, changes, **filters):
        if not filters or not changes:
            raise ValueError("missing update fields or filter")
        stmt = _write(model, "update", tuple(filters), tuple(changes))
        values = {**changes, **{"where_" + key: value for key, value in filters.items()}}
        return self._query(str(stmt), tuple(values[key] for key in stmt.positiontup))
