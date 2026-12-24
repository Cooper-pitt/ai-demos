-- The two database roles the MCP server can connect as. Runs after seed.sql.
-- Both can only read. Only finance can read products.unit_cost.
-- The passwords come from .env, passed in by docker-compose.yml.

\getenv sales_password SALES_PASSWORD
\getenv finance_password FINANCE_PASSWORD
CREATE ROLE sales LOGIN PASSWORD :'sales_password';
CREATE ROLE finance LOGIN PASSWORD :'finance_password';

-- By default every role may create temporary tables. Neither role needs to.
REVOKE TEMPORARY ON DATABASE business FROM PUBLIC;

GRANT USAGE ON SCHEMA public TO sales, finance;

GRANT SELECT ON customers, orders, order_lines, refunds, inventory TO sales, finance;

GRANT SELECT ON products TO finance;
-- A column list instead of the whole table: unit_cost is left out.
GRANT SELECT (product_id, name, category, list_price) ON products TO sales;
