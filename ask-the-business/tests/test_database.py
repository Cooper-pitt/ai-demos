"""What Postgres enforces on its own, and whether every metric runs. No model."""

import json
import os
import subprocess
from pathlib import Path

import psycopg
import pytest
from conftest import connect_as_admin

from ask_the_business import database, guard
from ask_the_business.server import load_metrics

METRICS = {metric["name"]: metric for metric in load_metrics()}


def metric_sql(name):
    return f"SELECT {METRICS[name]['sql']} {METRICS[name]['from']}"


def single_value(sql, role="finance"):
    return database.fetch(role, sql)["rows"][0][0]


@pytest.mark.parametrize("sql", ["SELECT unit_cost FROM products", "SELECT * FROM products"])
def test_sales_cannot_read_cost(sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        database.fetch("sales", sql)


def test_sales_is_not_shown_the_cost_column():
    def columns(role):
        return [c.split()[0] for c in database.describe(role)["products"]]

    assert "unit_cost" not in columns("sales")
    assert "unit_cost" in columns("finance")


@pytest.mark.parametrize("role", database.ROLES)
@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO refunds VALUES (999999, 1, '2026-01-01', 1)",
        "UPDATE inventory SET on_hand = 0",
        "DELETE FROM refunds",
        "DROP TABLE refunds",
    ],
)
@pytest.mark.parametrize("read_only", [True, False], ids=["read-only", "grants only"])
def test_database_refuses_writes_without_the_guard(role, sql, read_only):
    refusals = (psycopg.errors.InsufficientPrivilege, psycopg.errors.ReadOnlySqlTransaction)
    with database.connect(role) as connection:
        connection.read_only = read_only
        with pytest.raises(refusals):
            connection.execute(sql)
        connection.rollback()


@pytest.mark.parametrize("role", database.ROLES)
def test_demo_roles_pass_the_startup_check(role):
    with database.connect(role) as connection:
        database.assert_read_only(connection)


def test_startup_check_rejects_a_role_that_can_write():
    with connect_as_admin() as admin, pytest.raises(database.UnsafeRole):
        database.assert_read_only(admin)


def test_a_result_is_cut_at_the_row_limit_and_says_so():
    result = database.fetch("sales", "SELECT order_id FROM orders")
    assert result["row_count"] == len(result["rows"]) == database.MAX_ROWS
    assert result["truncated"]


def test_a_slow_query_is_cancelled_by_the_timeout():
    with pytest.raises(psycopg.errors.QueryCanceled):
        database.fetch("sales", "SELECT pg_sleep(30)")


@pytest.mark.parametrize("name", METRICS)
def test_every_metric_passes_the_guard_and_runs(name):
    sql = metric_sql(name)
    guard.check(sql)
    assert database.fetch("finance", sql)["rows"]


@pytest.mark.parametrize("name", METRICS)
@pytest.mark.parametrize("role", database.ROLES)
def test_each_metric_runs_for_exactly_the_roles_it_lists(role, name):
    listed = role in METRICS[name].get("requires_role", database.ROLES)
    assert allowed(role, metric_sql(name)) == listed


def test_blocked_units_are_never_counted_as_available():
    def by_product(name):
        sql = f"SELECT p.name, {METRICS[name]['sql']} {METRICS[name]['from']} GROUP BY p.name"
        return dict(database.fetch("operations", sql)["rows"])

    available, blocked = by_product("available_to_sell"), by_product("blocked_stock")
    assert blocked == {"Detox Kit": 200, "Ginger Drops": 150}
    on_hand = "SELECT p.name, i.on_hand FROM inventory i JOIN products p USING (product_id)"
    assert available == dict(database.fetch("operations", on_hand)["rows"])
    released = """
        SELECT p.name, SUM(l.quantity) FROM inventory_lots l
        JOIN products p USING (product_id) WHERE l.qa_status = 'released' GROUP BY p.name
    """
    nonzero = {name: units for name, units in available.items() if units}
    assert nonzero == dict(database.fetch("operations", released)["rows"])


def test_net_revenue_does_not_double_count_refunds():
    """Cross-check the joined metric against two totals that need no refund join."""
    completed = "FROM order_lines l JOIN orders o USING (order_id) WHERE o.status = 'completed'"
    sold = single_value(f"SELECT SUM(l.quantity * l.unit_price - l.discount) {completed}")
    refunded = single_value(
        "SELECT SUM(amount) FROM refunds WHERE order_line_id IN "
        f"(SELECT l.order_line_id {completed})"
    )
    assert single_value(metric_sql("net_revenue")) == sold - refunded


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT repeat('x', 100000000)",  # one huge value
        "SELECT repeat('x', 1000) FROM orders",  # many medium rows
        "SELECT 1 AS _measured, repeat('x', 300000);  -- a name that could hide the rest",
    ],
)
def test_an_oversized_result_is_refused(sql):
    with pytest.raises(database.ResultTooLarge):
        database.fetch("sales", sql)


def test_size_limit_is_checked_again_while_reading(monkeypatch):
    # The first measurement is switched off, as if the data had grown after it.
    monkeypatch.setattr(database, "_refuse_if_too_large", lambda connection, sql: None)
    with pytest.raises(database.ResultTooLarge):
        database.fetch("sales", "SELECT repeat('x', 1000) FROM orders")


@pytest.mark.parametrize("measured_first", [True, False], ids=["measuring", "reading"])
def test_slow_rows_share_one_timeout(measured_first, monkeypatch):
    """Each row is quick but all of them are not, so a limit per row would never trigger."""
    if not measured_first:
        monkeypatch.setattr(database, "_refuse_if_too_large", lambda connection, sql: None)
    with pytest.raises(psycopg.errors.QueryCanceled):
        database.fetch("sales", "SELECT pg_sleep(0.1) FROM generate_series(1, 100)")


@pytest.mark.parametrize(
    "sql, row",
    [
        ("SELECT 'a;b';", ["a;b"]),
        ("SELECT 1 AS n, 2 AS n ;; -- two columns, one name", [1, 2]),
    ],
)
def test_measuring_does_not_change_what_is_accepted(sql, row):
    assert database.fetch("sales", sql)["rows"] == [row]


@pytest.mark.parametrize("role", database.ROLES)
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT lo_create(0)",
        "SELECT lo_creat(-1)",
        "SELECT lo_from_bytea(0, 'x')",
        "SELECT lo_put(1, 0, 'x')",
        "SELECT lo_unlink(1)",
    ],
)
def test_the_database_alone_refuses_large_object_functions(role, sql):
    with database.connect(role) as connection:
        connection.read_only = False
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute(sql)
        connection.rollback()


ENV_VALUES = {
    "plain": "abc123",
    "double quotes": '"abc 123"',
    "single quotes": "'abc # 123'",
    "comment after": "abc123 # note",
    "hash without a space": "abc#123",
    "comment after quotes": '"abc" # note',
    "escaped quote": '"a\\"b"',
    "quote inside": 'ab"c',
    "dollar in single quotes": "'a$b'",
}


@pytest.mark.parametrize("raw", ENV_VALUES.values(), ids=ENV_VALUES.keys())
def test_env_file_is_read_the_way_compose_reads_it(raw, tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    # SALES_PASSWORD appears twice to check that the last line wins.
    env_file.write_text(
        f"POSTGRES_PASSWORD=x\nSALES_PASSWORD=first\nSALES_PASSWORD={raw}\n"
        "FINANCE_PASSWORD=x\nOPERATIONS_PASSWORD=x\n",
        encoding="utf-8",
    )
    for user in ("postgres", *database.ROLES):
        monkeypatch.delenv(f"{user.upper()}_PASSWORD", raising=False)
    monkeypatch.setattr(database, "ENV_PATH", env_file)
    config = subprocess.run(
        ["docker", "compose", "--env-file", str(env_file), "config", "--format", "json"],
        cwd=Path(__file__).parents[1],
        env=os.environ.copy(),
        capture_output=True,
        check=True,
    )
    environment = json.loads(config.stdout)["services"]["db"]["environment"]
    # `config` writes a literal $ as $$.
    assert database.password("sales") == environment["SALES_PASSWORD"].replace("$$", "$")


@pytest.mark.parametrize("raw", ['"abc', "'abc", "a$b", '"a$b"'])
def test_env_values_that_cannot_be_read_safely_are_refused(raw, tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(f"SALES_PASSWORD={raw}\n", encoding="utf-8")
    monkeypatch.delenv("SALES_PASSWORD", raising=False)
    monkeypatch.setattr(database, "ENV_PATH", env_file)
    with pytest.raises(RuntimeError, match="SALES_PASSWORD"):
        database.password("sales")


def test_there_are_32_stock_lots_and_30_are_released():
    with connect_as_admin() as admin:
        row = admin.execute(
            "SELECT count(*), count(*) FILTER (WHERE qa_status = 'released') FROM inventory_lots"
        ).fetchone()
    assert row == (32, 30)


def test_released_lots_add_up_to_on_hand_for_every_product():
    query = """
        SELECT count(*), count(*) FILTER (WHERE i.on_hand IS DISTINCT FROM COALESCE(l.units, 0))
        FROM products p
        LEFT JOIN inventory i USING (product_id)
        LEFT JOIN (SELECT product_id, SUM(quantity) AS units FROM inventory_lots
                   WHERE qa_status = 'released' GROUP BY product_id) l USING (product_id)
    """
    with connect_as_admin() as admin:
        assert admin.execute(query).fetchone() == (30, 0)


# Every column in the database, and which of them each role must be able to read.
COLUMNS = {
    "customers": "customer_id name type created_on",
    "products": "product_id name category list_price unit_cost",
    "orders": "order_id customer_id order_date channel status",
    "order_lines": "order_line_id order_id product_id quantity unit_price discount",
    "refunds": "refund_id order_line_id refund_date amount",
    "inventory": "product_id on_hand reorder_point",
    "inventory_lots": "lot_number product_id quantity qa_status received_on",
}
SALES_TABLES = ("customers", "orders", "order_lines", "refunds", "inventory")
READABLE = {
    "sales": {table: COLUMNS[table] for table in SALES_TABLES}
    | {"products": "product_id name category list_price"},
    "finance": COLUMNS,
    "operations": {table: COLUMNS[table] for table in ("orders", "inventory", "inventory_lots")}
    | {
        "products": "product_id name category",
        "order_lines": "order_line_id order_id product_id quantity",
    },
}


def test_the_expected_column_list_matches_the_database():
    query = """
        SELECT table_name, column_name FROM information_schema.columns
        WHERE table_schema = 'public'
    """
    with connect_as_admin() as admin:
        found = set(admin.execute(query))
    assert found == {(table, c) for table, columns in COLUMNS.items() for c in columns.split()}


def allowed(role, sql):
    guard.check(sql)
    try:
        database.fetch(role, sql)
    except psycopg.errors.InsufficientPrivilege:
        return False
    return True


@pytest.mark.parametrize("table", COLUMNS)
@pytest.mark.parametrize("role", database.ROLES)
def test_each_role_reads_exactly_its_columns(role, table):
    readable = READABLE[role].get(table, "").split()
    for column in COLUMNS[table].split():
        assert allowed(role, f"SELECT {column} FROM {table} LIMIT 1") == (column in readable), (
            column
        )
    every_column = readable == COLUMNS[table].split()
    assert allowed(role, f"SELECT * FROM {table} LIMIT 1") == every_column
    # A role that is not shown a column must not be able to filter on it either.
    for column in set(COLUMNS[table].split()) - set(readable):
        assert not allowed(role, f"SELECT 1 FROM {table} WHERE {column} IS NOT NULL LIMIT 1")


@pytest.mark.parametrize("role", database.ROLES)
def test_each_role_is_described_only_its_columns(role):
    described = database.describe(role)
    assert {t: {c.split()[0] for c in columns} for t, columns in described.items()} == {
        t: set(columns.split()) for t, columns in READABLE[role].items()
    }


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(r.refunded) {from_}",
        "SELECT COUNT(DISTINCT o.order_id) {from_} AND r.refunded > 0",
        "SELECT COUNT(*) {from_} AND r.order_line_id IS NULL",
    ],
)
def test_operations_learns_nothing_from_refunds_through_a_metric_join(sql):
    """order_count runs for operations only because its refunds join is never read."""
    assert not allowed("operations", sql.format(from_=METRICS["order_count"]["from"]))
