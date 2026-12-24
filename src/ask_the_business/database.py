"""Everything that talks to Postgres."""

import os
from pathlib import Path
from typing import Any

import psycopg

ROLES = ("sales", "finance")
DATABASE = "business"
MAX_ROWS = 500
TIMEOUT_MS = 5000
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


class UnsafeRole(Exception):
    """The connected role can do more than read."""


def password(user: str) -> str:
    """`user`'s password, from the environment or else .env. Compose uses the same order."""
    name = f"{user.upper()}_PASSWORD"
    if name in os.environ:
        return os.environ[name]
    if ENV_PATH.is_file():
        for line in ENV_PATH.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name:
                return value.strip()
    raise RuntimeError(f"{name} is not set; copy .env.example to .env and fill it in")


def connect(role: str, database: str = DATABASE) -> psycopg.Connection:
    """A read-only connection as `role`, with a statement timeout."""
    connection = psycopg.connect(
        host="127.0.0.1",
        port=15434,
        dbname=database,
        user=role,
        password=password(role),
        connect_timeout=5,
        options=f"-c statement_timeout={TIMEOUT_MS}",
    )
    connection.read_only = True
    return connection


def fetch(role: str, sql: str, database: str = DATABASE) -> dict[str, Any]:
    """Run `sql` exactly as written and return at most MAX_ROWS rows."""
    # A named (server-side) cursor reads only the rows asked for, so a huge result is
    # never loaded in full. Postgres also accepts only queries in a cursor.
    with connect(role, database) as connection, connection.cursor(name="ask") as cursor:
        cursor.execute(sql)
        rows = cursor.fetchmany(MAX_ROWS + 1)
        columns = [column.name for column in cursor.description]
    return {
        "columns": columns,
        "rows": [list(row) for row in rows[:MAX_ROWS]],
        "row_count": min(len(rows), MAX_ROWS),
        "truncated": len(rows) > MAX_ROWS,
    }


def describe(role: str, database: str = DATABASE) -> dict[str, list[str]]:
    """Table and column names. Postgres lists only the columns this role can read."""
    query = """
        SELECT table_name, column_name || ' ' || data_type
        FROM information_schema.columns
        WHERE table_schema = 'public'
        ORDER BY table_name, ordinal_position
    """
    tables: dict[str, list[str]] = {}
    with connect(role, database) as connection:
        for table, column in connection.execute(query):
            tables.setdefault(table, []).append(column)
    return tables


def assert_read_only(connection: psycopg.Connection) -> None:
    """Raise UnsafeRole if the connected role is a superuser or can write to any table."""
    query = """
        SELECT
            (SELECT rolsuper FROM pg_roles WHERE rolname = current_user)
            OR has_schema_privilege('public', 'CREATE')
            OR EXISTS (
                SELECT 1 FROM pg_tables
                WHERE schemaname = 'public'
                  AND (has_any_column_privilege(
                           format('%I.%I', schemaname, tablename), 'INSERT, UPDATE')
                       OR has_table_privilege(
                           format('%I.%I', schemaname, tablename), 'DELETE, TRUNCATE'))
            )
    """
    if connection.execute(query).fetchone()[0]:
        raise UnsafeRole("the database role can write; refusing to start")
