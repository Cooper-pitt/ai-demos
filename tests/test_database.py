"""What Postgres enforces on its own, and whether every metric runs. No model."""

import psycopg
import pytest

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
    admin = psycopg.connect(
        host="127.0.0.1",
        port=15434,
        dbname="business",
        user="postgres",
        password=database.password("postgres"),
    )
    with admin, pytest.raises(database.UnsafeRole):
        database.assert_read_only(admin)


def test_row_limit():
    result = database.fetch("sales", "SELECT order_id FROM orders")
    assert result["row_count"] == len(result["rows"]) == database.MAX_ROWS
    assert result["truncated"]


def test_statement_timeout():
    with pytest.raises(psycopg.errors.QueryCanceled):
        database.fetch("sales", "SELECT pg_sleep(30)")


@pytest.mark.parametrize("name", METRICS)
def test_every_metric_passes_the_guard_and_runs(name):
    sql = metric_sql(name)
    guard.check(sql)
    assert database.fetch("finance", sql)["rows"]


@pytest.mark.parametrize("name", METRICS)
def test_only_gross_margin_is_closed_to_sales(name):
    if METRICS[name].get("requires_role") == "finance":
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            database.fetch("sales", metric_sql(name))
    else:
        database.fetch("sales", metric_sql(name))


def test_net_revenue_does_not_double_count_refunds():
    """Cross-check the joined metric against two totals that need no refund join."""
    completed = "FROM order_lines l JOIN orders o USING (order_id) WHERE o.status = 'completed'"
    sold = single_value(f"SELECT SUM(l.quantity * l.unit_price - l.discount) {completed}")
    refunded = single_value(
        "SELECT SUM(amount) FROM refunds WHERE order_line_id IN "
        f"(SELECT l.order_line_id {completed})"
    )
    assert single_value(metric_sql("net_revenue")) == sold - refunded
