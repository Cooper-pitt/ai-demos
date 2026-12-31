-- The three read-only logins the server uses, and what each may read. This is where access
-- to the business tables is enforced. Runs after seed.sql and seed_lots.sql.
-- Run by: Postgres, when the database is first created (see docker-compose.yml).
-- Without it: the three logins would not exist, so the server could not connect.

-- The rules live in the database so that they hold whatever SQL the model writes. Only
-- finance can read products.unit_cost. Operations can read stock and units, but no
-- customers, refunds, prices or costs.
-- The passwords come from .env, passed in by docker-compose.yml.

-- \getenv copies an environment variable into psql, so no password is written here.
\getenv sales_password SALES_PASSWORD
\getenv finance_password FINANCE_PASSWORD
\getenv operations_password OPERATIONS_PASSWORD
CREATE ROLE sales LOGIN PASSWORD :'sales_password';
CREATE ROLE finance LOGIN PASSWORD :'finance_password';
CREATE ROLE operations LOGIN PASSWORD :'operations_password';

-- By default every role may create temporary tables. None of these roles needs to.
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

-- Nothing is readable until granted here, so a new table stays closed until someone
-- decides who may read it.
GRANT USAGE ON SCHEMA public TO sales, finance, operations;

GRANT SELECT ON customers, orders, order_lines, refunds, inventory TO sales, finance;

GRANT SELECT ON products TO finance;
-- A column list instead of the whole table: unit_cost is left out.
GRANT SELECT (product_id, name, category, list_price) ON products TO sales;

GRANT SELECT ON inventory_lots TO finance, operations;

GRANT SELECT ON inventory, orders TO operations;
-- Column lists again: no list_price or unit_cost, and no unit_price or discount.
GRANT SELECT (product_id, name, category) ON products TO operations;
GRANT SELECT (order_line_id, order_id, product_id, quantity) ON order_lines TO operations;
