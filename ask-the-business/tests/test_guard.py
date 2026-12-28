"""The SQL checks. No database and no model."""

import pytest

from ask_the_business import guard

REFUSED = {
    "insert": "INSERT INTO refunds VALUES (1, 1, '2026-01-01', 1)",
    "update": "UPDATE inventory SET on_hand = 0",
    "delete": "DELETE FROM orders",
    "drop": "DROP TABLE orders",
    "two statements": "SELECT 1; DELETE FROM orders",
    "two selects": "SELECT 1; SELECT 2",
    "write in a CTE": "WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone",
    "select into": "SELECT * INTO copy FROM orders",
    "row lock": "SELECT * FROM orders FOR UPDATE",
    "copy": "COPY orders TO STDOUT",
    "explain": "EXPLAIN SELECT 1",
    "setting": "SET statement_timeout = 0",
    "system table": "SELECT * FROM pg_user",
    "system schema": "SELECT * FROM information_schema.tables",
    "WITH name used outside its scope": "SELECT * FROM (WITH secret AS (SELECT 1) "
    "SELECT * FROM secret) a, secret",
    "WITH name used before it exists": "WITH a AS (SELECT * FROM secret), "
    "secret AS (SELECT 1) SELECT * FROM a",
    "WITH name used by itself": "WITH secret AS (SELECT * FROM secret) SELECT * FROM secret",
    "server version": "SELECT version()",
    "system table lookup": "SELECT 'pg_authid'::regclass",
    "role lookup": "SELECT CAST('finance' AS regrole)",
    "qualified lookup type": "SELECT 'now'::pg_catalog.regproc",
    "array of lookups": "SELECT '{orders}'::regclass[]",
    "CTE hiding a system table": "WITH pg_user AS (SELECT * FROM pg_user) SELECT * FROM pg_user",
    "quoted name": 'SELECT * FROM "Orders"',
    "table function": "SELECT * FROM generate_series(1, 1000000000)",
    "SQL in a string": "SELECT query_to_xml('SELECT * FROM pg_user', true, true, '')",
    "changes a setting": "SELECT set_config('statement_timeout', '0', false)",
    "sleep": "SELECT pg_catalog.pg_sleep(60)",
    "quoted function": 'SELECT "pg_sleep"(60)',
    "empty": "",
    "nested too deeply": "SELECT " + "(" * 5000 + "1" + ")" * 5000,
    "not SQL": "SELECT FROM WHERE (",
}

ALLOWED = {
    "simple": "SELECT name FROM products",
    "trailing semicolon and comment": "SELECT name FROM products; -- done",
    "schema and capitals": "SELECT * FROM public.Orders",
    "CTE": "WITH m AS (SELECT order_date FROM orders) SELECT count(*) FROM m",
    "union": "SELECT name FROM products UNION SELECT name FROM customers",
    "WITH using an earlier name": "WITH a AS (SELECT 1), b AS (SELECT * FROM a) SELECT * FROM b",
    "WITH name in a subquery": "WITH a AS (SELECT 1) SELECT * FROM (SELECT * FROM a) s",
    "recursive WITH": "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r "
    "WHERE n < 3) SELECT * FROM r",
    "WITH over a union": "WITH a AS (SELECT 1) SELECT * FROM a UNION SELECT * FROM a",
    "subquery": "SELECT name FROM customers WHERE customer_id NOT IN "
    "(SELECT customer_id FROM orders)",
    "date and window functions": "SELECT to_char(order_date, 'YYYY-MM'), "
    "date_trunc('month', order_date), EXTRACT(YEAR FROM order_date), "
    "row_number() OVER (ORDER BY order_date) FROM orders",
}


@pytest.mark.parametrize("sql", REFUSED.values(), ids=REFUSED.keys())
def test_the_guard_refuses_anything_but_a_safe_select(sql):
    with pytest.raises(guard.Refused):
        guard.check(sql)


@pytest.mark.parametrize("sql", ALLOWED.values(), ids=ALLOWED.keys())
def test_the_guard_allows_ordinary_selects(sql):
    guard.check(sql)
