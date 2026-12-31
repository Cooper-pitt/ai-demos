"""Checks the model's SQL before run_query sends it to the database.

This is the first of two layers. The second is Postgres: a role that can only read,
inside a read-only transaction.

Called by: run_query in server.py, before database.fetch(). The tests call it directly.
Without it: Postgres would still refuse writes and hidden columns, but this code would not stop
reads of system tables or calls to risky functions such as set_config or query_to_xml.
"""

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

# A list of what is allowed, so that anything new is refused until someone adds it.
ALLOWED_TABLES = frozenset(
    {"customers", "products", "orders", "order_lines", "refunds", "inventory", "inventory_lots"}
)

# sqlglot knows the ordinary functions (sum, round, date_trunc, ...). Anything it does not
# recognise is refused unless listed here, because some Postgres functions can run SQL
# from a string (query_to_xml) or change settings (set_config).
EXTRA_FUNCTIONS = frozenset({"age"})


class Refused(Exception):
    """The query is not allowed. The message says why."""


def check(sql: str) -> None:
    """Return None if `sql` is one SELECT over the allowed tables. Otherwise raise Refused.

    It also refuses unrecognised functions, casts to reg* types and SQL that cannot be read.

    In: the SQL text. Out: nothing; passing means no error. It changes nothing in the SQL.
    Why: a bad query is stopped with a clear reason before it reaches Postgres.
    """
    # The SQL is parsed, not matched as text, so comments, quoting and nesting cannot hide
    # what a query does.
    try:
        parsed = sqlglot.parse(sql, dialect="postgres")
    except (sqlglot.errors.SqlglotError, RecursionError) as error:
        raise Refused("the SQL could not be parsed") from error

    # Exactly one, so a second statement cannot ride along after a harmless SELECT.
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
    _check_types(query)


def _check_tables(query: exp.Expression) -> None:
    """In: the parsed query. Raises Refused for any table that is not on the list.

    Why: it keeps queries to the business tables, away from system tables and other schemas.
    """
    cte_names = {cte.alias for cte in query.find_all(exp.CTE)}
    # A WITH name such as pg_user could otherwise hide a read of a system table.
    if any(name.startswith("pg_") for name in cte_names):
        raise Refused("names starting with pg_ are not allowed")

    for table in query.find_all(exp.Table):
        in_public = table.db in ("", "public") and not table.catalog
        is_cte = not table.db and table.name in _visible_ctes(table)
        if not in_public or not (table.name in ALLOWED_TABLES or is_cte):
            name = table.sql(dialect="postgres")
            raise Refused(f"table not allowed: {name}")


def _visible_ctes(node: exp.Expression) -> set[str]:
    """The WITH names that `node` can actually refer to, following Postgres scope rules.

    In: a table in the parsed query. Out: a set of names. Why: elsewhere the same name means
    a real table, which has to be on the allowed list.
    """
    names: set[str] = set()
    while parent := node.parent:
        if isinstance(parent, exp.With):
            # Inside one WITH entry: earlier entries are visible, and itself if RECURSIVE.
            end = node.index + 1 if parent.args.get("recursive") else node.index
            names.update(cte.alias for cte in parent.expressions[:end])
            node = parent.parent  # Skip the query that owns this WITH; it is handled.
            continue
        if not isinstance(node, exp.With):
            for child in parent.args.values():
                if isinstance(child, exp.With):
                    names.update(cte.alias for cte in child.expressions)
        node = parent
    return names


def _check_types(query: exp.Expression) -> None:
    """In: the parsed query. Raises Refused for a cast to a reg* type.

    Why: such a cast reads the system catalogs without naming a table.
    """
    # Casting to regclass, regrole and the like looks names up in the system catalogs.
    for cast in query.find_all(exp.Cast):
        name = cast.to.sql(dialect="postgres").lower().replace('"', "").split(".")[-1]
        if name.startswith("reg"):
            raise Refused(f"type not allowed: {name}")


def _check_functions(query: exp.Expression) -> None:
    """In: the parsed query. Raises Refused for version() or an unrecognised function.

    Why: some Postgres functions can run SQL from a string or change settings.
    """
    if query.find(exp.CurrentVersion):
        raise Refused("function not allowed: version")
    for function in query.find_all(exp.Anonymous):
        if function.name.lower() not in EXTRA_FUNCTIONS:
            raise Refused(f"function not allowed: {function.name}")
