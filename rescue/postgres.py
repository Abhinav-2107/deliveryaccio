"""Postgres storage adapter for request-based deployments."""
from contextlib import contextmanager

import psycopg

from .service import Store


class Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


class Cursor:
    def __init__(self, cursor):
        self.cursor = cursor

    def fetchone(self):
        row = self.cursor.fetchone()
        return Row(row) if row is not None else None

    def fetchall(self):
        return [Row(row) for row in self.cursor.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class Connection:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, args=()):
        sql = sql.replace("?", "%s")
        if "INSERT OR IGNORE INTO opted" in sql:
            sql = sql.replace("INSERT OR IGNORE", "INSERT") + " ON CONFLICT DO NOTHING"
        return Cursor(self.conn.execute(sql, args))

    def executescript(self, script):
        script = script.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
        for statement in script.split(";"):
            if statement.strip():
                self.execute(statement)


class PostgresStore(Store):
    @contextmanager
    def db(self):
        from psycopg.rows import dict_row
        with psycopg.connect(self.path, row_factory=dict_row) as conn:
            yield Connection(conn)
