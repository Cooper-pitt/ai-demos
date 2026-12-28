"""The business value measures, checked against the same sums done in Python."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

import psycopg
import pytest
from conftest import connect_as_admin

from ask_the_business import database
from ask_the_business.server import load_metrics

METRICS = {metric["name"]: metric for metric in load_metrics()}


def metric_sql(name, select="", tail=""):
    return f"SELECT {select}{METRICS[name]['sql']} {METRICS[name]['from']} {tail}"


def rows(sql):
    with connect_as_admin() as admin:
        return admin.execute(sql).fetchall()


@pytest.fixture(scope="module")
def by_hand():
    """Units sold in the window and stock per product, worked out without the metric SQL."""
    lines = rows(
        "SELECT o.order_date, o.status, l.product_id, l.quantity "
        "FROM order_lines l JOIN orders o USING (order_id)"
    )
    latest = max(day for (day,) in rows("SELECT order_date FROM orders"))
    sold = defaultdict(int)
    for day, status, product, quantity in lines:
        if status == "completed" and latest - timedelta(days=90) < day <= latest:
            sold[product] += quantity
    stock = rows(
        "SELECT product_id, p.name, i.on_hand, p.list_price, p.unit_cost "
        "FROM inventory i JOIN products p USING (product_id)"
    )
    return sold, stock


def test_days_of_stock_matches_the_same_sum_in_python(by_hand):
    sold, stock = by_hand
    found = {
        row[0]: row[1:] for row in database.fetch("finance", metric_sql("days_of_stock"))["rows"]
    }
    assert len(found) == len(stock) == 30
    for product, name, on_hand, _, _ in stock:
        units = sold[product]
        days = round(Decimal(on_hand * 90) / units, 1) if units else None
        assert found[name] == [on_hand, units, days], name


def test_slow_stock_value_matches_the_same_sum_in_python(by_hand):
    sold, stock = by_hand
    expected = sum(
        on_hand * cost
        for product, _, on_hand, _, cost in stock
        if not sold[product] or Decimal(on_hand * 90) / sold[product] > 180
    )
    assert database.fetch("finance", metric_sql("slow_stock_value"))["rows"] == [[expected]]


def test_blocked_stock_value_matches_the_same_sum_in_python(by_hand):
    _, stock = by_hand
    price = {name: (list_price, cost) for _, name, _, list_price, cost in stock}
    blocked = {"Detox Kit": 200, "Ginger Drops": 150}
    expected = [sum(units * price[name][i] for name, units in blocked.items()) for i in (0, 1)]
    assert database.fetch("finance", metric_sql("blocked_stock_value"))["rows"] == [expected]


def test_gross_profit_matches_net_revenue_less_cost_and_gross_margin():
    group = "GROUP BY o.channel ORDER BY o.channel"

    def by_channel(name):
        sql = metric_sql(name, "o.channel, ", group)
        return dict(database.fetch("finance", sql)["rows"])

    profit, net, margin = map(by_channel, ("gross_profit", "net_revenue", "gross_margin"))
    cost = dict(
        rows(
            "SELECT o.channel, SUM(l.quantity * p.unit_cost) FROM orders o "
            "JOIN order_lines l USING (order_id) JOIN products p USING (product_id) "
            "WHERE o.status = 'completed' GROUP BY o.channel"
        )
    )
    assert set(profit) == {"online", "practitioner"}
    for channel, value in profit.items():
        assert value == net[channel] - cost[channel]
        assert float(value / net[channel]) == pytest.approx(float(margin[channel]))


@pytest.mark.parametrize("role", ["sales", "operations"])
@pytest.mark.parametrize("name", ["gross_profit", "slow_stock_value", "blocked_stock_value"])
def test_the_database_refuses_finance_measures(role, name):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        database.fetch(role, metric_sql(name))


@pytest.mark.parametrize("role", database.ROLES)
def test_every_role_gets_the_same_days_of_stock(role):
    sql = metric_sql("days_of_stock", tail="ORDER BY p.name")
    assert database.fetch(role, sql) == database.fetch("finance", sql)


@pytest.fixture
def changed_data():
    """An admin connection whose changes are always rolled back."""
    with connect_as_admin() as admin:
        try:
            yield admin
        finally:
            admin.rollback()


def add_product(admin, on_hand, sales=()):
    """A made-up product costing 2.00. `sales` is (days before the latest order, status, units)."""
    admin.execute("INSERT INTO products VALUES (901, 'Test Product', 'Energy', 10, 2)")
    admin.execute("INSERT INTO inventory VALUES (901, %s, 0)", [on_hand])
    for number, (days_ago, status, units) in enumerate(sales, 90001):
        admin.execute(
            "INSERT INTO orders SELECT %s, 1, MAX(order_date) - %s::int, 'online', %s "
            "FROM orders WHERE order_id < 90001",
            [number, days_ago, status],
        )
        admin.execute(
            "INSERT INTO order_lines VALUES (%s, %s, 901, %s, 10, 0)", [number, number, units]
        )


def product_and_slow_value(admin):
    sql = metric_sql("days_of_stock", tail="AND p.product_id = 901")
    slow = metric_sql("slow_stock_value", tail="AND p.product_id = 901")
    return admin.execute(sql).fetchone()[1:], admin.execute(slow).fetchone()[0]


@pytest.mark.parametrize(
    "sales",
    [(), [(90, "completed", 500), (200, "completed", 500)], [(0, "cancelled", 500)]],
    ids=["never sold", "sold only before the window", "only cancelled"],
)
def test_a_product_with_no_recent_sales_is_slow(changed_data, sales):
    add_product(changed_data, 7, sales)
    assert product_and_slow_value(changed_data) == ((7, 0, None), 14)


@pytest.mark.parametrize("on_hand, slow_value", [(20, 0), (21, 42)], ids=["180 days", "189 days"])
def test_slow_means_more_than_180_days(changed_data, on_hand, slow_value):
    add_product(changed_data, on_hand, [(89, "completed", 10)])  # the window's first day
    (_, units, days), value = product_and_slow_value(changed_data)
    assert (units, days, value) == (10, on_hand * 9, slow_value)


def test_threshold_settings_are_filled_into_the_metrics():
    for metric in METRICS.values():
        assert not any("{" in value for value in metric.values() if isinstance(value, str))
    assert "- 90" in METRICS["days_of_stock"]["from"]
    assert "> 180 * s.units" in METRICS["slow_stock_value"]["sql"]
    assert "more than 180 days" in METRICS["slow_stock_value"]["meaning"]
