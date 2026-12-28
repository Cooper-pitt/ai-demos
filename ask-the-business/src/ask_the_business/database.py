"""Everything that talks to Postgres."""

import json
import os
import re
import time
from pathlib import Path
from typing import Any

import psycopg
import sqlglot
from sqlglot.tokens import TokenType

ROLES = ("sales", "finance", "operations")
DATABASE = "business"
MAX_ROWS = 500
MAX_BYTES = 200_000
TIMEOUT_MS = 5000
MAX_PASSAGES = 3
MAX_QUESTION = 500
# Words that say a question is about a document, not what it is about.
GENERIC_WORDS = ("company", "document", "policy", "procedure")
ENV_PATH = Path(__file__).resolve().parents[2] / ".env"


class UnsafeRole(Exception):
    """The connected role can do more than read."""


class ResultTooLarge(Exception):
    """The result is over MAX_BYTES."""

    def __init__(self) -> None:
        super().__init__(
            f"the result was too large (over {MAX_BYTES:,} bytes); "
            "select fewer columns or rows, or total them"
        )


def password(user: str) -> str:
    """`user`'s password, from the environment or else .env. Compose uses the same order."""
    name = f"{user.upper()}_PASSWORD"
    if name in os.environ:
        return os.environ[name]
    found = None
    if ENV_PATH.is_file():
        for line in ENV_PATH.read_text(encoding="utf-8-sig").splitlines():
            key, separator, value = line.partition("=")
            if separator and key.strip() == name:
                found = value  # As in Compose, the last line for a name wins.
    if found is None:
        raise RuntimeError(f"{name} is not set; copy .env.example to .env and fill it in")
    return _env_value(name, found)


def _env_value(name: str, raw: str) -> str:
    """The text after `=` in .env, read the way Docker Compose reads it.

    Compose also replaces $NAME outside single quotes. That is refused here, not copied.
    """
    raw = raw.strip()
    if raw.startswith("'"):
        match = re.fullmatch(r"'((?:\\'|[^'])*)'\s*(?:#.*)?", raw)
        if match:
            return match[1].replace("\\'", "'")
    else:
        if raw.startswith('"'):
            match = re.fullmatch(r'"((?:\\.|[^"\\])*)"\s*(?:#.*)?', raw)
            value = match[1] if match else None
        else:
            value = re.split(r"\s+#", raw)[0].rstrip()
        if value is not None:
            if re.search(r"(?<!\\)\$", value):
                raise RuntimeError(f"{name} contains $; put the value in single quotes in .env")
            if raw.startswith('"'):
                escapes = {"n": "\n", "r": "\r", "t": "\t"}
                value = re.sub(r'\\([nrt\\"$])', lambda m: escapes.get(m[1], m[1]), value)
            return value
    raise RuntimeError(f"{name} has an unmatched quote in .env")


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
    """Run `sql` and return at most MAX_ROWS rows and MAX_BYTES bytes."""
    with connect(role, database) as connection:
        _refuse_if_too_large(connection, sql)
        # A named (server-side) cursor reads only the rows asked for, so a huge result is
        # never loaded in full. Postgres also accepts only queries in a cursor.
        with connection.cursor(name="ask") as cursor:
            cursor.execute(sql)
            columns = [column.name for column in cursor.description]
            rows: list[list[Any]] = []
            size = 0
            deadline = time.monotonic() + TIMEOUT_MS / 1000
            # One row at a time. The data may differ from what was measured, so count again.
            while len(rows) <= MAX_ROWS:
                # Each fetch is its own statement, so give it only the time that is left.
                left = max(1, int((deadline - time.monotonic()) * 1000))
                connection.execute(f"SET LOCAL statement_timeout = {left}")
                if (row := cursor.fetchone()) is None:
                    break
                size += len(json.dumps(row, default=str).encode())
                if size > MAX_BYTES:
                    raise ResultTooLarge
                rows.append(list(row))
    return {
        "columns": columns,
        "rows": rows[:MAX_ROWS],
        "row_count": min(len(rows), MAX_ROWS),
        "truncated": len(rows) > MAX_ROWS,
    }


def _refuse_if_too_large(connection: psycopg.Connection, sql: str) -> None:
    """Measure the result inside Postgres, so that a huge value is never sent here.

    This runs the query once more than returning it does. No result data comes back.
    """
    tokens = sqlglot.tokenize(sql, dialect="postgres")
    while tokens and tokens[-1].token_type == TokenType.SEMICOLON:
        tokens.pop()
    body = sql[: tokens[-1].end + 1] if tokens else sql
    # One statement, so one timeout. It stops at the first row that passes the limit.
    measure = (
        "SELECT 1 FROM (SELECT sum(octet_length(ROW(_measured.*)::text)) "
        "OVER (ROWS UNBOUNDED PRECEDING) AS total "
        f"FROM (SELECT * FROM (\n{body}\n) AS _query LIMIT {MAX_ROWS + 1}) AS _measured"
        f") AS _totals WHERE total > {MAX_BYTES} LIMIT 1"
    )
    with connection.cursor(name="measure") as cursor:
        cursor.execute(measure)
        if cursor.fetchone():
            raise ResultTooLarge


def search(role: str, question: str, database: str = DATABASE) -> list[dict[str, str]]:
    """The document sections that match `question`, best first, at most MAX_PASSAGES.

    A section must share two different words with the question (one, if the question has only
    one), so a single chance word is not reported as a match. Words are compared by their
    English stem. Row-level security decides which sections `role` can see.
    """
    query = """
        WITH words AS (
            SELECT lexeme FROM unnest(to_tsvector('english', %(question)s))
            WHERE lexeme <> ALL (
                tsvector_to_array(to_tsvector('english', %(generic)s))
            )
        )
        SELECT file_name, heading, passage
        FROM docs.sections AS s
        CROSS JOIN LATERAL (
            SELECT count(*) AS shared FROM words
            WHERE lexeme = ANY (tsvector_to_array(s.search))
        ) AS m
        CROSS JOIN LATERAL (
            SELECT count(*) AS in_heading FROM words
            WHERE lexeme = ANY (tsvector_to_array(to_tsvector('english', s.heading)))
        ) AS h
        WHERE shared > 0 AND shared >= LEAST(2, (SELECT count(*) FROM words))
        ORDER BY shared DESC, in_heading DESC, file_name, section_no
        LIMIT %(limit)s
    """
    values = {"question": question, "generic": " ".join(GENERIC_WORDS), "limit": MAX_PASSAGES}
    with connect(role, database) as connection:
        return [
            {"file": file, "heading": heading, "passage": passage}
            for file, heading, passage in connection.execute(query, values)
        ]


def list_sections(role: str, database: str = DATABASE) -> list[dict[str, str]]:
    """Every document section `role` can see, without its text."""
    query = """
        SELECT file_name, heading, summary FROM docs.sections ORDER BY file_name, section_no
    """
    with connect(role, database) as connection:
        return [
            {"file": file, "heading": heading, "summary": summary}
            for file, heading, summary in connection.execute(query)
        ]


def open_section(role: str, file: str, heading: str, database: str = DATABASE) -> list[dict]:
    """The named section, or nothing. A hidden section and a missing one look the same."""
    query = """
        SELECT file_name, heading, passage FROM docs.sections
        WHERE file_name = %s AND heading = %s
    """
    with connect(role, database) as connection:
        return [
            {"file": file, "heading": heading, "passage": passage}
            for file, heading, passage in connection.execute(query, [file, heading])
        ]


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
                WHERE schemaname IN ('public', 'docs')
                  AND (has_any_column_privilege(
                           format('%I.%I', schemaname, tablename), 'INSERT, UPDATE')
                       OR has_table_privilege(
                           format('%I.%I', schemaname, tablename), 'DELETE, TRUNCATE'))
            )
    """
    if connection.execute(query).fetchone()[0]:
        raise UnsafeRole("the database role can write; refusing to start")
