"""SQLAlchemy 映射与实际 MySQL 字段的核对。"""

from dataclasses import dataclass, fields
from functools import cache
from typing import Self

from sqlalchemy.dialects import mysql
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase, MappedAsDataclass

STORAGE = dict(mysql_engine="InnoDB", mysql_charset="utf8mb4", mysql_collate="utf8mb4_0900_bin")


class SequenceNumber(mysql.BIGINT):
    # MySQL 允许非主键的唯一列自增。SQLAlchemy 默认只为主键生成 AUTO_INCREMENT。
    cache_ok = True


@compiles(SequenceNumber, "mysql")
def _sequence_number(type_, compiler, **kw):
    return "BIGINT AUTO_INCREMENT"


class Row(MappedAsDataclass, DeclarativeBase):
    __table_args__ = STORAGE

    @classmethod
    @cache
    def columns(cls) -> tuple[str, ...]:
        return tuple(field.name for field in fields(cls))

    def values(self) -> tuple:
        return tuple(getattr(self, name) for name in self.columns())

    def record(self) -> dict:
        return {name: getattr(self, name) for name in self.columns()}

    @classmethod
    def rows(cls, cursor):
        return (cls(*row) for row in cursor)

    @classmethod
    def one(cls, cursor) -> Self | None:
        row = cursor.fetchone()
        return None if row is None else cls(*row)


class Definition(Row):
    __abstract__ = True


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    sql_type: str
    nullable: bool
    default: str | None
    auto_increment: bool
    key_position: int | None


def schema(model):
    table = model.__table__
    key = tuple(table.primary_key.columns.keys())
    dialect = mysql.dialect()
    for field in table.columns:
        sequence = isinstance(field.type, SequenceNumber)
        type_name = "bigint" if sequence else field.type.compile(dialect=dialect).lower()
        yield Column(field.name, "int" if type_name == "integer" else type_name, field.nullable,
                     str(field.server_default.arg) if field.server_default is not None else None,
                     sequence or field.autoincrement is True,
                     key.index(field.name) + 1 if field.name in key else None)
