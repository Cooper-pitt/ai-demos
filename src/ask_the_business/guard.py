"""Checks a query before it reaches the database.

This is the first of two layers. The second is Postgres itself: the server connects
with a role that can only read, inside a read-only transaction.
"""

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

ALLOWED_TABLES = frozenset(
    {"customers", "products", "orders", "order_lines", "refunds", "inventory"}
)

# sqlglot knows the ordinary functions (sum, round, date_trunc, ...). Anything it does not
# recognise is refused unless listed here, because some Postgres functions can run SQL
# from a string (query_to_xml) or change settings (set_config).
EXTRA_FUNCTIONS = frozenset({"age"})


class Refused(Exception):
    """The query is not allowed. The message says why."""


def check(sql: str) -> None:
    """Raise Refused unless `sql` is one SELECT over the allowed tables."""
    try:
        parsed = sqlglot.parse(sql, dialect="postgres")
    except (sqlglot.errors.SqlglotError, RecursionError) as error:
        raise Refused("the SQL could not be parsed") from error

    statements = [s for s in parsed if s and not isinstance(s, exp.Semicolon)]
    if len(statements) != 1:
        raise Refused("send exactly one statement")

    # Apply Postgres casing rules: unquoted names are lower case, quoted names are kept.
    query = normalize_identifiers(statements[0], dialect="postgres")

    # find() searches the whole tree, so a write hidden inside a WITH clause is caught.
    writes = (exp.DML, exp.DDL, exp.Command, exp.Into, exp.Lock)
    if not isinstance(query, exp.Query) or query.find(*writes):
        raise Refused("only SELECT is allowed")

    _check_tables(query)
    _check_functions(query)


def _check_tables(query: exp.Expression) -> None:
    cte_names = {cte.alias for cte in query.find_all(exp.CTE)}
    # A WITH name such as pg_user could otherwise hide a read of a system table.
    if any(name.startswith("pg_") for name in cte_names):
        raise Refused("names starting with pg_ are not allowed")

    for table in query.find_all(exp.Table):
        in_public = table.db in ("", "public") and not table.catalog
        is_cte = table.name in cte_names and not table.db
        if not in_public or not (table.name in ALLOWED_TABLES or is_cte):
            name = table.sql(dialect="postgres")
            raise Refused(f"table not allowed: {name}")


def _check_functions(query: exp.Expression) -> None:
    for function in query.find_all(exp.Anonymous):
        if function.name.lower() not in EXTRA_FUNCTIONS:
            raise Refused(f"function not allowed: {function.name}")
