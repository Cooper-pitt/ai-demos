-- Made-up stock lots. Load after seed.sql, which stays unchanged.
-- Rule: inventory.on_hand counts released units only, so released lots always add up to it.
DROP TABLE IF EXISTS inventory_lots;
CREATE TABLE inventory_lots (
    lot_number text PRIMARY KEY,
    product_id int NOT NULL REFERENCES products,
    quantity   int NOT NULL CHECK (quantity > 0),
    qa_status  text NOT NULL CHECK (qa_status IN ('released', 'quality_hold', 'testing')),
    received_on date NOT NULL
);

-- One released lot for every product that has stock.
INSERT INTO inventory_lots
SELECT 'LOT-' || lpad(product_id::text, 3, '0') || '-A', product_id, on_hand, 'released',
       DATE '2026-09-01' + product_id
FROM inventory
WHERE on_hand > 0;

-- Two low products have more stock that can't be sold yet.
INSERT INTO inventory_lots
SELECT v.lot_number, p.product_id, v.quantity, v.qa_status, v.received_on
FROM (VALUES ('LOT-DETOX-B',  'Detox Kit',    200, 'quality_hold', DATE '2026-11-17'),
             ('LOT-GINGER-B', 'Ginger Drops', 150, 'testing',      DATE '2026-11-23'))
     AS v (lot_number, product, quantity, qa_status, received_on)
JOIN products p ON p.name = v.product;
