"""Write test_questions.md: 15 business questions with the SQL idea and the expected answer.

Expected answers are computed in plain Python (Decimal) straight from the CSV files, so
they do not depend on any database.

    python backend/data/build_test_questions.py
"""

from __future__ import annotations

import json
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from common import DATA_DIR, read_table

CENT = Decimal("0.01")
Q2 = ("2026-04-01", "2026-07-01")
Q3 = ("2026-07-01", "2026-10-01")

LINE_NET_CTE = """\
WITH line_net AS (          -- one row per delivered order line
  SELECT oi.id AS order_item_id, oi.order_id, oi.product_id, o.customer_id, o.order_date,
         oi.quantity, oi.quantity * oi.unit_price - oi.discount AS line_value,
         oi.quantity * oi.unit_price - oi.discount - COALESCE(r.refunded, 0) AS net_revenue
  FROM order_items oi
  JOIN orders o ON o.id = oi.order_id
  LEFT JOIN (SELECT order_item_id, SUM(refund_amount) AS refunded
             FROM returns GROUP BY order_item_id) r ON r.order_item_id = oi.id
  WHERE o.status = 'delivered'
)"""


def money(value: Decimal) -> str:
    return f"${value.quantize(CENT, rounding=ROUND_HALF_UP):,.2f}"


def pct(value: Decimal | float, digits: int = 1) -> str:
    return f"{float(value) * 100:+.{digits}f}%"


def expected(columns: list[tuple[str, str]], rows: list[list]) -> dict:
    """Machine-readable expected result of a reference query (compared by tests/db)."""
    return {
        "columns": [{"name": name, "kind": kind} for name, kind in columns],
        "rows": [[str(value) for value in row] for row in rows],
    }


def md_table(headers: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def in_window(order_date: str, window: tuple[str, str]) -> bool:
    return window[0] <= order_date[:10] < window[1]


def assert_no_tie(values: list, label: str) -> None:
    if any(a == b for a, b in zip(values, values[1:])):
        raise SystemExit(f"Ambiguous answer for {label}: two neighbouring values are tied.")


class Data:
    def __init__(self) -> None:
        self.customers = {r["id"]: r for r in read_table("customers")}
        self.categories = {r["id"]: r["name"] for r in read_table("categories")}
        self.suppliers = {r["id"]: r["name"] for r in read_table("suppliers")}
        self.products = {r["id"]: r for r in read_table("products")}
        self.promotions = {r["id"]: r for r in read_table("promotions")}
        self.orders = {r["id"]: r for r in read_table("orders")}
        self.items = read_table("order_items")
        self.payments = read_table("payments")
        self.shipments = read_table("shipments")
        self.inventory = {r["product_id"]: r for r in read_table("inventory")}
        self.returns = read_table("returns")
        self.reviews = read_table("reviews")

        refunds = defaultdict(Decimal)
        for r in self.returns:
            refunds[r["order_item_id"]] += Decimal(r["refund_amount"])
        self.lines = []  # delivered order lines
        for item in self.items:
            order = self.orders[item["order_id"]]
            if order["status"] != "delivered":
                continue
            value = Decimal(item["unit_price"]) * int(item["quantity"]) - Decimal(item["discount"])
            product = self.products[item["product_id"]]
            self.lines.append(
                {
                    "item": item,
                    "order": order,
                    "product": product,
                    "quantity": int(item["quantity"]),
                    "value": value,
                    "net": value - refunds[item["id"]],
                    "cost": Decimal(product["cost_price"]) * int(item["quantity"]),
                }
            )


def q1_category_growth(d: Data):
    q2, q3 = defaultdict(Decimal), defaultdict(Decimal)
    for line in d.lines:
        name = d.categories[line["product"]["category_id"]]
        date = line["order"]["order_date"]
        if in_window(date, Q2):
            q2[name] += line["net"]
        elif in_window(date, Q3):
            q3[name] += line["net"]
    growth = sorted(((q3[c] / q2[c] - 1, c) for c in q2), reverse=True)
    assert_no_tie([g for g, _ in growth], "Q1")
    top = growth[0]
    biggest_gain = max(q2, key=lambda c: q3[c] - q2[c])
    sql = """\
SELECT c.name,
       SUM(net_revenue) FILTER (WHERE order_date >= '2026-04-01' AND order_date < '2026-07-01') AS q2_revenue,
       SUM(net_revenue) FILTER (WHERE order_date >= '2026-07-01' AND order_date < '2026-10-01') AS q3_revenue,
       SUM(net_revenue) FILTER (WHERE order_date >= '2026-07-01' AND order_date < '2026-10-01')
         / SUM(net_revenue) FILTER (WHERE order_date >= '2026-04-01' AND order_date < '2026-07-01') - 1 AS growth
FROM line_net ln
JOIN products p ON p.id = ln.product_id
JOIN categories c ON c.id = p.category_id
WHERE order_date >= '2026-04-01' AND order_date < '2026-10-01'
GROUP BY c.name
ORDER BY growth DESC
LIMIT 1;"""
    answer = (
        f"**{top[1]}**, {pct(top[0])} (Q2 {money(q2[top[1]])} -> Q3 {money(q3[top[1]])}).\n\n"
        + md_table(
            ["Category", "Q2 2026", "Q3 2026", "Growth"],
            [[c, money(q2[c]), money(q3[c]), pct(g)] for g, c in growth],
        )
        + f"\n\nGrowth is a percentage. In absolute dollars **{biggest_gain}** added the most ({money(q3[biggest_gain] - q2[biggest_gain])}), "
        "so an answer should not confuse the two. The SQL above uses `LIMIT 1`; drop it to list every category."
    )
    return (
        sql,
        answer,
        "Revenue growth = Q3 net revenue / Q2 net revenue - 1.",
        expected(
            [("name", "text"), ("q2_revenue", "money"), ("q3_revenue", "money"), ("growth", "ratio")],
            [[top[1], q2[top[1]], q3[top[1]], top[0]]],
        ),
    )


def q2_total_revenue(d: Data):
    q2 = sum((x["net"] for x in d.lines if in_window(x["order"]["order_date"], Q2)), Decimal(0))
    q3 = sum((x["net"] for x in d.lines if in_window(x["order"]["order_date"], Q3)), Decimal(0))
    sql = """\
SELECT SUM(net_revenue) FILTER (WHERE order_date >= '2026-07-01' AND order_date < '2026-10-01') AS q3_revenue,
       SUM(net_revenue) FILTER (WHERE order_date >= '2026-04-01' AND order_date < '2026-07-01') AS q2_revenue
FROM line_net;"""
    answer = f"Q3 2026 net revenue is **{money(q3)}**, against {money(q2)} in Q2 2026 (**{pct(q3 / q2 - 1)}**)."
    return sql, answer, "", expected([("q3_revenue", "money"), ("q2_revenue", "money")], [[q3, q2]])


def q3_best_month_2025(d: Data):
    by_month = defaultdict(Decimal)
    for x in d.lines:
        if x["order"]["order_date"].startswith("2025-"):
            by_month[x["order"]["order_date"][:7]] += x["net"]
    ranked = sorted(by_month.items(), key=lambda kv: -kv[1])
    assert_no_tie([v for _, v in ranked], "Q3")
    sql = """\
SELECT TO_CHAR(order_date, 'YYYY-MM') AS month, SUM(net_revenue) AS net_revenue
FROM line_net
WHERE order_date >= '2025-01-01' AND order_date < '2026-01-01'
GROUP BY 1
ORDER BY net_revenue DESC
LIMIT 3;"""
    answer = f"**{ranked[0][0]}** was the best month with {money(ranked[0][1])}.\n\n" + md_table(
        ["Month", "Net revenue"], [[m, money(v)] for m, v in ranked[:3]]
    )
    return (
        sql,
        answer,
        "Shows the November/December seasonal peak.",
        expected([("month", "text"), ("net_revenue", "money")], [[m, v] for m, v in ranked[:3]]),
    )


def q4_top_customers(d: Data):
    by_customer = defaultdict(Decimal)
    for x in d.lines:
        if in_window(x["order"]["order_date"], Q3):
            by_customer[x["order"]["customer_id"]] += x["net"]
    ranked = sorted(by_customer.items(), key=lambda kv: (-kv[1], int(kv[0])))[:6]
    assert_no_tie([ranked[4][1], ranked[5][1]], "Q4 top 5 boundary")
    assert_no_tie([v for _, v in ranked[:5]], "Q4")
    sql = """\
SELECT c.id, c.full_name, SUM(ln.net_revenue) AS net_revenue
FROM line_net ln
JOIN customers c ON c.id = ln.customer_id
WHERE ln.order_date >= '2026-07-01' AND ln.order_date < '2026-10-01'
GROUP BY c.id, c.full_name
ORDER BY net_revenue DESC
LIMIT 5;"""
    answer = md_table(
        ["Rank", "Customer id", "Customer", "Net revenue"],
        [[str(i), cid, d.customers[cid]["full_name"], money(v)] for i, (cid, v) in enumerate(ranked[:5], 1)],
    )
    return (
        sql,
        answer,
        "Names are fake; customers are listed by net revenue after refunds.",
        expected(
            [("id", "int"), ("full_name", "text"), ("net_revenue", "money")],
            [[cid, d.customers[cid]["full_name"], v] for cid, v in ranked[:5]],
        ),
    )


def q5_average_order_value(d: Data):
    def aov(window):
        totals = defaultdict(Decimal)
        for x in d.lines:
            if in_window(x["order"]["order_date"], window):
                totals[x["order"]["id"]] += x["value"]
        return sum(totals.values(), Decimal(0)) / len(totals), len(totals)

    (a3, n3), (a2, n2) = aov(Q3), aov(Q2)
    sql = """\
SELECT SUM(line_value) / COUNT(DISTINCT order_id) AS avg_order_value
FROM line_net
WHERE order_date >= '2026-07-01' AND order_date < '2026-10-01';"""
    answer = f"Q3 2026: **{money(a3)}** across {n3:,} delivered orders. Q2 2026: {money(a2)} across {n2:,} orders ({pct(a3 / a2 - 1)})."
    return (
        sql,
        answer,
        "Average order value = sum of (quantity x unit_price - discount) / delivered orders, before refunds.",
        expected([("avg_order_value", "money")], [[a3]]),
    )


def q6_return_rate(d: Data):
    units, returned = defaultdict(int), defaultdict(int)
    delivered_items = {x["item"]["id"]: x for x in d.lines}
    for x in d.lines:
        units[d.categories[x["product"]["category_id"]]] += x["quantity"]
    for r in d.returns:
        x = delivered_items[r["order_item_id"]]
        returned[d.categories[x["product"]["category_id"]]] += int(r["quantity"])
    ranked = sorted(((returned[c] / units[c], c) for c in units), reverse=True)
    assert_no_tie([r for r, _ in ranked], "Q6")
    sql = """\
SELECT c.name,
       SUM(COALESCE(r.returned_qty, 0))::numeric / SUM(ln.quantity) AS return_rate
FROM line_net ln
JOIN products p ON p.id = ln.product_id
JOIN categories c ON c.id = p.category_id
LEFT JOIN (SELECT order_item_id, SUM(quantity) AS returned_qty
           FROM returns GROUP BY order_item_id) r ON r.order_item_id = ln.order_item_id
GROUP BY c.name
ORDER BY return_rate DESC;"""
    answer = f"**{ranked[0][1]}** ({ranked[0][0]:.1%} of units returned).\n\n" + md_table(
        ["Category", "Units sold", "Units returned", "Return rate"],
        [[c, f"{units[c]:,}", f"{returned[c]:,}", f"{r:.1%}"] for r, c in ranked],
    )
    return (
        sql,
        answer,
        "All time, delivered orders. Return rate = units returned / units sold.",
        expected(
            [("name", "text"), ("return_rate", "ratio")],
            [[c, Decimal(returned[c]) / Decimal(units[c])] for _, c in ranked],
        ),
    )


def q7_late_carrier(d: Data):
    stats = defaultdict(lambda: [0, 0])
    for s in d.shipments:
        if s["delivered_at"]:
            stats[s["carrier"]][0] += 1
            stats[s["carrier"]][1] += s["delivered_at"] > s["promised_at"]
    ranked = sorted(((late / total, c, total, late) for c, (total, late) in stats.items()), reverse=True)
    assert_no_tie([r[0] for r in ranked], "Q7")
    sql = """\
SELECT carrier,
       COUNT(*) AS delivered,
       COUNT(*) FILTER (WHERE delivered_at > promised_at) AS late,
       COUNT(*) FILTER (WHERE delivered_at > promised_at)::numeric / COUNT(*) AS late_rate
FROM shipments
WHERE delivered_at IS NOT NULL
GROUP BY carrier
ORDER BY late_rate DESC;"""
    answer = f"**{ranked[0][1]}** has the highest late-delivery rate ({ranked[0][0]:.1%}).\n\n" + md_table(
        ["Carrier", "Delivered", "Late", "Late rate"],
        [[c, f"{t:,}", f"{late:,}", f"{r:.1%}"] for r, c, t, late in ranked],
    )
    return (
        sql,
        answer,
        "Late means delivered_at is after promised_at.",
        expected(
            [("carrier", "text"), ("delivered", "int"), ("late", "int"), ("late_rate", "ratio")],
            [[c, t, late, Decimal(late) / Decimal(t)] for _, c, t, late in ranked],
        ),
    )


def q8_low_stock(d: Data):
    units = defaultdict(int)
    for x in d.lines:
        if in_window(x["order"]["order_date"], Q3):
            units[x["product"]["id"]] += x["quantity"]
    ranking = sorted(units.items(), key=lambda kv: (-kv[1], int(kv[0])))
    assert_no_tie([ranking[19][1], ranking[20][1]], "Q8 boundary")
    low = [
        (pid, u, d.inventory[pid])
        for pid, u in ranking[:20]
        if int(d.inventory[pid]["stock_quantity"]) < int(d.inventory[pid]["reorder_level"])
    ]
    sql = """\
WITH best_sellers AS (
  SELECT product_id, SUM(quantity) AS units_sold
  FROM line_net
  WHERE order_date >= '2026-07-01' AND order_date < '2026-10-01'
  GROUP BY product_id
  ORDER BY units_sold DESC
  LIMIT 20
)
SELECT p.name, b.units_sold, i.stock_quantity, i.reorder_level
FROM best_sellers b
JOIN products p ON p.id = b.product_id
JOIN inventory i ON i.product_id = b.product_id
WHERE i.stock_quantity < i.reorder_level
ORDER BY b.units_sold DESC;"""
    answer = f"**{len(low)}** of the top 20 best sellers are below their reorder level.\n\n" + md_table(
        ["Product id", "Product", "Units sold Q3", "Stock", "Reorder level"],
        [
            [pid, d.products[pid]["name"], str(u), inv["stock_quantity"], inv["reorder_level"]]
            for pid, u, inv in low
        ],
    )
    return (
        sql,
        answer,
        "Best sellers = top 20 products by units sold in Jul-Sep 2026 (delivered orders). Inventory is a snapshot at 17 Dec 2026.",
        expected(
            [("name", "text"), ("units_sold", "int"), ("stock_quantity", "int"), ("reorder_level", "int")],
            [[d.products[pid]["name"], u, inv["stock_quantity"], inv["reorder_level"]] for pid, u, inv in low],
        ),
    )


def q9_failed_then_paid(d: Data):
    statuses = defaultdict(set)
    for p in d.payments:
        statuses[p["order_id"]].add(p["status"])
    q3_orders = [o for o in d.orders.values() if in_window(o["order_date"], Q3)]
    hit = [o for o in q3_orders if statuses[o["id"]] == {"failed", "paid"}]
    sql = """\
SELECT COUNT(*) AS orders_with_retry,
       COUNT(*)::numeric / (SELECT COUNT(*) FROM orders
                            WHERE order_date >= '2026-07-01' AND order_date < '2026-10-01') AS share
FROM orders o
WHERE o.order_date >= '2026-07-01' AND o.order_date < '2026-10-01'
  AND EXISTS (SELECT 1 FROM payments p WHERE p.order_id = o.id AND p.status = 'failed')
  AND EXISTS (SELECT 1 FROM payments p WHERE p.order_id = o.id AND p.status = 'paid');"""
    answer = f"**{len(hit):,}** of {len(q3_orders):,} orders placed in Q3 2026 ({len(hit) / len(q3_orders):.1%}) had a failed payment before a successful one."
    return (
        sql,
        answer,
        "All orders placed in the quarter are counted in the denominator, including cancelled ones.",
        expected(
            [("orders_with_retry", "int"), ("share", "ratio")],
            [[len(hit), Decimal(len(hit)) / Decimal(len(q3_orders))]],
        ),
    )


def q10_promotion_discount(d: Data):
    by_promo = defaultdict(Decimal)
    orders_by_promo = defaultdict(set)
    for x in d.lines:
        o = x["order"]
        if o["order_date"].startswith("2026-") and o["promotion_id"]:
            code = d.promotions[o["promotion_id"]]["code"]
            by_promo[code] += Decimal(x["item"]["discount"])
            orders_by_promo[code].add(o["id"])
    ranked = sorted(by_promo.items(), key=lambda kv: -kv[1])
    assert_no_tie([v for _, v in ranked], "Q10")
    sql = """\
SELECT pr.code, SUM(oi.discount) AS discount_given, COUNT(DISTINCT o.id) AS orders
FROM orders o
JOIN promotions pr ON pr.id = o.promotion_id
JOIN order_items oi ON oi.order_id = o.id
WHERE o.status = 'delivered'
  AND o.order_date >= '2026-01-01' AND o.order_date < '2027-01-01'
GROUP BY pr.code
ORDER BY discount_given DESC
LIMIT 3;"""
    answer = f"**{ranked[0][0]}** gave away the most ({money(ranked[0][1])}).\n\n" + md_table(
        ["Promotion", "Discount given", "Orders"],
        [[c, money(v), f"{len(orders_by_promo[c]):,}"] for c, v in ranked[:3]],
    )
    return (
        sql,
        answer,
        "Delivered orders placed in 2026 (to 17 Dec). Discount is the sum of order_items.discount.",
        expected(
            [("code", "text"), ("discount_given", "money"), ("orders", "int")],
            [[c, v, len(orders_by_promo[c])] for c, v in ranked[:3]],
        ),
    )


def q11_supplier_revenue(d: Data):
    by_supplier = defaultdict(Decimal)
    for x in d.lines:
        if in_window(x["order"]["order_date"], Q3):
            by_supplier[x["product"]["supplier_id"]] += x["net"]
    ranked = sorted(by_supplier.items(), key=lambda kv: -kv[1])
    assert_no_tie([v for _, v in ranked], "Q11")
    sql = """\
SELECT s.name, SUM(ln.net_revenue) AS net_revenue
FROM line_net ln
JOIN products p ON p.id = ln.product_id
JOIN suppliers s ON s.id = p.supplier_id
WHERE ln.order_date >= '2026-07-01' AND ln.order_date < '2026-10-01'
GROUP BY s.name
ORDER BY net_revenue DESC
LIMIT 3;"""
    answer = md_table(
        ["Rank", "Supplier", "Net revenue Q3 2026"],
        [[str(i), d.suppliers[sid], money(v)] for i, (sid, v) in enumerate(ranked[:3], 1)],
    )
    return (
        sql,
        answer,
        "",
        expected([("name", "text"), ("net_revenue", "money")], [[d.suppliers[sid], v] for sid, v in ranked[:3]]),
    )


def q12_lowest_rated(d: Data):
    ratings = defaultdict(list)
    for r in d.reviews:
        ratings[r["product_id"]].append(int(r["rating"]))
    eligible = [(Decimal(sum(v)) / len(v), pid, len(v)) for pid, v in ratings.items() if len(v) >= 10]
    ranked = sorted(eligible, key=lambda t: (t[0], int(t[1])))
    assert_no_tie([a for a, _, _ in ranked[:4]], "Q12")
    sql = """\
SELECT p.name, ROUND(AVG(r.rating), 2) AS avg_rating, COUNT(*) AS reviews
FROM reviews r
JOIN products p ON p.id = r.product_id
GROUP BY p.id, p.name
HAVING COUNT(*) >= 10
ORDER BY AVG(r.rating) ASC
LIMIT 3;"""
    answer = md_table(
        ["Product", "Average rating", "Reviews"],
        [[d.products[pid]["name"], f"{avg:.2f}", str(n)] for avg, pid, n in ranked[:3]],
    )
    return (
        sql,
        answer,
        "Only products with at least 10 reviews are eligible. All-time.",
        expected(
            [("name", "text"), ("avg_rating", "money"), ("reviews", "int")],
            [[d.products[pid]["name"], avg, n] for avg, pid, n in ranked[:3]],
        ),
    )


def q13_retention(d: Data):
    def buyers(window):
        return {x["order"]["customer_id"] for x in d.lines if in_window(x["order"]["order_date"], window)}

    b2, b3 = buyers(Q2), buyers(Q3)
    kept = b2 & b3
    sql = """\
WITH q2 AS (SELECT DISTINCT customer_id FROM line_net
            WHERE order_date >= '2026-04-01' AND order_date < '2026-07-01'),
     q3 AS (SELECT DISTINCT customer_id FROM line_net
            WHERE order_date >= '2026-07-01' AND order_date < '2026-10-01')
SELECT COUNT(*) AS q2_customers,
       COUNT(q3.customer_id) AS also_bought_in_q3,
       COUNT(q3.customer_id)::numeric / COUNT(*) AS retention
FROM q2 LEFT JOIN q3 USING (customer_id);"""
    answer = (
        f"**{len(kept):,}** of {len(b2):,} customers who bought in Q2 2026 bought again in Q3 2026 "
        f"(**{len(kept) / len(b2):.1%}**)."
    )
    return (
        sql,
        answer,
        "A buyer is a customer with at least one delivered order in the quarter.",
        expected(
            [("q2_customers", "int"), ("also_bought_in_q3", "int"), ("retention", "ratio")],
            [[len(b2), len(kept), Decimal(len(kept)) / Decimal(len(b2))]],
        ),
    )


def q14_country_revenue(d: Data):
    by_country = defaultdict(Decimal)
    for x in d.lines:
        if in_window(x["order"]["order_date"], Q3):
            by_country[d.customers[x["order"]["customer_id"]]["country"]] += x["net"]
    ranked = sorted(by_country.items(), key=lambda kv: -kv[1])
    assert_no_tie([v for _, v in ranked], "Q14")
    total = sum(by_country.values(), Decimal(0))
    sql = """\
SELECT c.country, SUM(ln.net_revenue) AS net_revenue
FROM line_net ln
JOIN customers c ON c.id = ln.customer_id
WHERE ln.order_date >= '2026-07-01' AND ln.order_date < '2026-10-01'
GROUP BY c.country
ORDER BY net_revenue DESC
LIMIT 3;"""
    answer = md_table(
        ["Country", "Net revenue Q3 2026", "Share"],
        [[c, money(v), f"{v / total:.1%}"] for c, v in ranked[:3]],
    )
    return (
        sql,
        answer,
        "Share is of total Q3 2026 net revenue.",
        expected([("country", "text"), ("net_revenue", "money")], [[c, v] for c, v in ranked[:3]]),
    )


def q15_margin(d: Data):
    value, cost = defaultdict(Decimal), defaultdict(Decimal)
    for x in d.lines:
        if in_window(x["order"]["order_date"], Q3):
            name = d.categories[x["product"]["category_id"]]
            value[name] += x["value"]
            cost[name] += x["cost"]
    ranked = sorted((((value[c] - cost[c]) / value[c], c) for c in value), reverse=True)
    assert_no_tie([m for m, _ in ranked], "Q15")
    sql = """\
SELECT c.name,
       (SUM(ln.line_value) - SUM(ln.quantity * p.cost_price)) / SUM(ln.line_value) AS gross_margin
FROM line_net ln
JOIN products p ON p.id = ln.product_id
JOIN categories c ON c.id = p.category_id
WHERE ln.order_date >= '2026-07-01' AND ln.order_date < '2026-10-01'
GROUP BY c.name
ORDER BY gross_margin DESC;"""
    answer = f"**{ranked[0][1]}** has the highest margin ({ranked[0][0]:.1%}) and **{ranked[-1][1]}** the lowest ({ranked[-1][0]:.1%}).\n\n" + md_table(
        ["Category", "Gross margin"], [[c, f"{m:.1%}"] for m, c in ranked]
    )
    return (
        sql,
        answer,
        "Gross margin = (line value - quantity x cost_price) / line value, delivered orders, before refunds.",
        expected([("name", "text"), ("gross_margin", "ratio")], [[c, m] for m, c in ranked]),
    )


QUESTIONS = [
    ("Which product category had the highest revenue growth over the last quarter?", q1_category_growth),
    ("What was total net revenue last quarter, and how did it change from the quarter before?", q2_total_revenue),
    ("Which month had the highest net revenue in 2025?", q3_best_month_2025),
    ("Who were our top 5 customers by net revenue last quarter?", q4_top_customers),
    ("What was the average order value last quarter compared with the quarter before?", q5_average_order_value),
    ("Which product category has the highest return rate?", q6_return_rate),
    ("Which carrier delivers late most often?", q7_late_carrier),
    ("Which of our top 20 best sellers last quarter are low on stock?", q8_low_stock),
    ("How many orders last quarter had a failed payment before a successful one?", q9_failed_then_paid),
    ("Which promotion gave away the most discount in 2026?", q10_promotion_discount),
    ("Which supplier's products earned the most net revenue last quarter?", q11_supplier_revenue),
    ("Which product with at least 10 reviews has the lowest average rating?", q12_lowest_rated),
    ("What share of customers who bought in Q2 2026 bought again in Q3 2026?", q13_retention),
    ("Which three countries brought in the most net revenue last quarter?", q14_country_revenue),
    ("Which product category has the highest gross margin last quarter?", q15_margin),
]

HEADER = """\
# QueryPilot test questions

Fifteen business questions for the sample company data, each with the SQL idea and the
**expected answer computed from the CSV files** in `csv/`.

> Generated by `build_test_questions.py`. Do not edit by hand: regenerate after changing the data.

## Conventions

- **"Last quarter" is Jul-Sep 2026 (Q3), compared with Apr-Jun 2026 (Q2).** The data runs to
  17 Dec 2026, so Oct-Dec 2026 is a partial quarter and is deliberately not used.
- **Net revenue** = `quantity x unit_price - discount - refunds`, for **delivered** orders only,
  dated by `orders.order_date` (refunds count against the order's date, not the return date).
- Money is in one currency (USD), shown with two decimals.
- Ranges use `>= start AND < next_start`, so the last day of a quarter is fully included.
- SQL is PostgreSQL-flavoured and is a guide to the idea, not the only correct query. A generated
  query is correct when it returns the expected answer.

## Shared definition: `line_net`

Most answers start from this CTE (one row per delivered order line). Each SQL idea below assumes it
is placed in front of the query.

```sql
{cte}
```
"""


def main() -> None:
    data = Data()
    parts = [HEADER.format(cte=LINE_NET_CTE)]
    answers = []
    for number, (question, builder) in enumerate(QUESTIONS, start=1):
        sql, answer, note, expected_rows = builder(data)
        parts.append(f"## {number}. {question}\n\n**SQL idea**\n\n```sql\n{sql}\n```\n\n**Expected answer**\n\n{answer}\n")
        if note:
            parts.append(f"_Note: {note}_\n")
        answers.append({"number": number, "question": question, **expected_rows})
    (DATA_DIR / "test_questions.md").write_text("\n".join(parts), encoding="utf-8")
    (DATA_DIR / "expected_answers.json").write_text(json.dumps(answers, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(QUESTIONS)} questions to {DATA_DIR / 'test_questions.md'} and expected_answers.json")


if __name__ == "__main__":
    main()
