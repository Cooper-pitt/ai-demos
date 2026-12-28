-- The two database roles the MCP server can connect as. Runs after seed.sql and seed_lots.sql.
-- Both can only read. Only finance can read products.unit_cost.
-- The passwords come from .env, passed in by docker-compose.yml.

\getenv sales_password SALES_PASSWORD
\getenv finance_password FINANCE_PASSWORD
CREATE ROLE sales LOGIN PASSWORD :'sales_password';
CREATE ROLE finance LOGIN PASSWORD :'finance_password';

-- By default every role may create temporary tables. Neither role needs to.
REVOKE TEMPORARY ON DATABASE business FROM PUBLIC;

-- By default every role may also write "large objects". Taking that from a role alone does
-- nothing, because the right comes from PUBLIC.
DO $$
DECLARE
    large_object_function regprocedure;
BEGIN
    FOR large_object_function IN
        SELECT oid FROM pg_proc
        WHERE pronamespace = 'pg_catalog'::regnamespace
          AND (proname LIKE 'lo\_%' OR proname IN ('loread', 'lowrite'))
    LOOP
        EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC', large_object_function);
    END LOOP;
END $$;

GRANT USAGE ON SCHEMA public TO sales, finance;

GRANT SELECT ON customers, orders, order_lines, refunds, inventory TO sales, finance;

GRANT SELECT ON products TO finance;
-- A column list instead of the whole table: unit_cost is left out.
GRANT SELECT (product_id, name, category, list_price) ON products TO sales;
