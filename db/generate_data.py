"""Writes seed.sql: a made-up supplement company, identical on every run."""
import random
import sys
from datetime import date, timedelta

R = random.Random(20261223)
START, END = date(2025, 1, 1), date(2026, 11, 30)

CATALOG = {  # category: (products, low price, high price, demand at start, demand at end)
    "Immune Support": (["Vitamin C Liquid", "Zinc Drops", "Elderberry Syrup", "Vitamin D3 Drops", "Immune Daily"], 24, 48, 1.3, 1.1),
    "Sleep & Calm": (["Magnesium Night", "Calm Drops", "Sleep Spray", "L-Theanine Liquid", "Evening Blend"], 26, 52, 0.7, 1.7),
    "Energy": (["B12 Spray", "CoQ10 Liquid", "Morning Blend", "Iron Drops", "Energy Daily"], 28, 64, 1.0, 1.2),
    "Gut Health": (["Digest Bitters", "Gut Daily", "Fiber Mix", "Ginger Drops", "Probiotic Liquid"], 22, 58, 1.0, 1.1),
    "Detox": (["Glutathione Liquid", "Binder Blend", "Milk Thistle Drops", "Detox Kit", "Liver Daily"], 38, 120, 0.9, 1.0),
    "Kids": (["Kids Multi Liquid", "Kids Vitamin D", "Kids Calm", "Kids Immune", "Kids Omega"], 18, 34, 0.6, 0.7),
}

products = []
for category, (names, low, high, d0, d1) in CATALOG.items():
    for name in names:
        price = R.randint(low, high) + 0.95
        cost = round(price * R.uniform(0.22, 0.46), 2)
        products.append((len(products) + 1, name, category, price, cost, d0 * R.uniform(0.5, 1.5), d1 / d0))

customers = []
for i in range(1, 501):
    kind = "practitioner" if R.random() < 0.18 else "consumer"
    customers.append((i, f"Customer {i:03d}", kind, START - timedelta(days=R.randint(0, 400))))
buyers = [c for c in customers if R.random() > 0.07]
first_day = {c[0]: START + timedelta(days=int(R.random() ** 2 * 600)) for c in buyers}
last_day = {c[0]: END if R.random() < 0.7 else first_day[c[0]] + timedelta(days=R.randint(20, 400)) for c in buyers}
weight = {c[0]: R.uniform(0.3, 2.0) * (3 if c[2] == "practitioner" else 1) for c in buyers}

days = (END - START).days + 1
orders, lines, refunds = [], [], []
dates = sorted(START + timedelta(days=int(days * R.random() ** 0.85)) for _ in range(8000))
for order_id, day in enumerate(dates, 1):
    active = [c for c in buyers if first_day[c[0]] <= day <= last_day[c[0]]]
    c = R.choices(active, [weight[x[0]] for x in active])[0]
    practitioner = c[2] == "practitioner"
    channel = "practitioner" if practitioner and R.random() < 0.85 else "online"
    status = "cancelled" if R.random() < 0.06 else "completed"
    orders.append((order_id, c[0], day, channel, status))
    progress = (day - START).days / days
    picks = set()
    for _ in range(R.choices([1, 2, 3, 4], [45, 30, 17, 8])[0]):
        picks.add(R.choices(products, [p[5] * p[6] ** progress for p in products])[0])
    for p in sorted(picks):
        qty = R.randint(3, 12) if channel == "practitioner" else R.choices([1, 2, 3], [70, 22, 8])[0]
        price = round(p[3] * (0.7 if channel == "practitioner" else 1), 2)
        discount = round(qty * price * R.choice([0.10, 0.15, 0.20]), 2) if R.random() < 0.25 else 0.0
        line_id = len(lines) + 1
        lines.append((line_id, order_id, p[0], qty, price, discount))
        if status == "completed" and R.random() < 0.05:
            paid = qty * price - discount
            amount = round(paid * R.choice([1, 1, 0.5, 0.25]), 2)
            when = min(day + timedelta(days=R.randint(2, 45)), END)
            refunds.append((len(refunds) + 1, line_id, when, amount))

inventory = []
for p in products:
    reorder = R.randint(4, 20) * 10
    on_hand = R.randint(0, reorder) if R.random() < 0.2 else reorder + R.randint(5, 600)
    inventory.append((p[0], on_hand, reorder))
inventory[7] = (8, inventory[7][2], inventory[7][2])  # exactly at the reorder point

SCHEMA = """-- Made-up data. No real company, customer or product figures.
DROP TABLE IF EXISTS refunds, order_lines, orders, inventory, products, customers CASCADE;
CREATE TABLE customers (customer_id int PRIMARY KEY, name text NOT NULL, type text NOT NULL, created_on date NOT NULL);
CREATE TABLE products (product_id int PRIMARY KEY, name text NOT NULL, category text NOT NULL, list_price numeric(10,2) NOT NULL, unit_cost numeric(10,2) NOT NULL);
CREATE TABLE orders (order_id int PRIMARY KEY, customer_id int NOT NULL REFERENCES customers, order_date date NOT NULL, channel text NOT NULL, status text NOT NULL);
-- discount is the total taken off the line, not per unit
CREATE TABLE order_lines (order_line_id int PRIMARY KEY, order_id int NOT NULL REFERENCES orders, product_id int NOT NULL REFERENCES products, quantity int NOT NULL, unit_price numeric(10,2) NOT NULL, discount numeric(10,2) NOT NULL);
CREATE TABLE refunds (refund_id int PRIMARY KEY, order_line_id int NOT NULL REFERENCES order_lines, refund_date date NOT NULL, amount numeric(10,2) NOT NULL);
CREATE TABLE inventory (product_id int PRIMARY KEY REFERENCES products, on_hand int NOT NULL, reorder_point int NOT NULL);
"""

def fmt(v):
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v) if isinstance(v, int) else "'" + str(v).replace("'", "''") + "'"

with open(sys.argv[1] if len(sys.argv) > 1 else "seed.sql", "w", newline="\n") as f:
    f.write(SCHEMA)
    for table, rows in [("customers", customers), ("products", [p[:5] for p in products]), ("orders", orders),
                        ("order_lines", lines), ("refunds", refunds), ("inventory", inventory)]:
        for i in range(0, len(rows), 500):
            f.write(f"INSERT INTO {table} VALUES\n")
            f.write(",\n".join("(" + ",".join(map(fmt, r)) + ")" for r in rows[i:i + 500]) + ";\n")
