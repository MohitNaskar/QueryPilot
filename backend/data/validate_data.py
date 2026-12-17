"""Validate the generated QueryPilot sample CSV files.

    python backend/data/validate_data.py

Reads only the CSV files (standard library, no database). Exits with status 1 if any
check fails.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable

from common import AS_OF, CSV_DIR, DATA_START, TABLE_COLUMNS, parse_ts, read_table

MONEY_RE = re.compile(r"^\d+\.\d{2}$")
PHONE_RE = re.compile(r"^\+1-\d{3}-555-01\d{2}$")
ORDER_STATUSES = {"pending", "processing", "shipped", "delivered", "cancelled"}
PAYMENT_STATUSES = {"paid", "failed"}
CHANNELS = {"web", "mobile_app", "marketplace", "call_center"}
PAYMENT_METHODS = {"credit_card", "debit_card", "paypal", "bank_transfer", "gift_card"}
RETURN_REASONS = {"defective", "wrong_size", "not_as_described", "changed_mind", "damaged_in_transit", "arrived_late"}

EXPECTED_ROWS = {
    "customers": (2000, 2000),
    "categories": (10, 10),
    "suppliers": (40, 40),
    "products": (300, 300),
    "orders": (20000, 20000),
    "order_items": (47000, 53000),
}


class Report:
    def __init__(self) -> None:
        self.failures = 0
        self.checks = 0

    def check(self, name: str, problems: list[str] | bool, detail: str = "") -> None:
        self.checks += 1
        if problems is True or problems == []:
            print(f"  PASS  {name}{f'  ({detail})' if detail else ''}")
            return
        self.failures += 1
        print(f"  FAIL  {name}")
        if isinstance(problems, list):
            print(f"        {len(problems):,} problem(s), first few:")
            for problem in problems[:5]:
                print(f"          - {problem}")
        else:
            print(f"        {detail}")

    def section(self, title: str) -> None:
        print(f"\n{title}")


def dec(value: str) -> Decimal:
    return Decimal(value)


def quarter_of(ts: datetime) -> str:
    return f"{ts.year}-Q{(ts.month - 1) // 3 + 1}"


def load() -> dict[str, list[dict[str, str]]]:
    missing = [n for n in TABLE_COLUMNS if not (CSV_DIR / f"{n}.csv").exists()]
    if missing:
        sys.exit(f"Missing CSV files: {', '.join(missing)}. Run generate_data.py first.")
    return {name: read_table(name) for name in TABLE_COLUMNS}


def check_structure(report: Report, t: dict[str, list[dict[str, str]]]) -> None:
    report.section("1. Files, columns and ids")
    for name, columns in TABLE_COLUMNS.items():
        path = CSV_DIR / f"{name}.csv"
        header = path.read_text(encoding="utf-8").split("\n", 1)[0].split(",")
        problems: list[str] = []
        if header != columns:
            problems.append(f"{name}: header {header} != {columns}")
        ids = [r["id"] for r in t[name]]
        if not all(i.isdigit() and int(i) > 0 for i in ids):
            problems.append(f"{name}: non-integer or non-positive id")
        elif len(set(ids)) != len(ids):
            problems.append(f"{name}: duplicate ids")
        elif sorted(int(i) for i in ids) != list(range(1, len(ids) + 1)):
            problems.append(f"{name}: ids are not 1..{len(ids)}")
        report.check(f"{name}: header and unique integer ids ({len(ids):,} rows)", problems)
    problems = [
        f"{name}: {len(t[name])} rows, expected {low}-{high}"
        for name, (low, high) in EXPECTED_ROWS.items()
        if not low <= len(t[name]) <= high
    ]
    report.check("row counts match the planned sizes", problems)


def check_foreign_keys(report: Report, t) -> None:
    report.section("2. Foreign keys")
    ids = {name: {r["id"] for r in rows} for name, rows in t.items()}
    links = [
        ("products", "category_id", "categories", False),
        ("products", "supplier_id", "suppliers", False),
        ("orders", "customer_id", "customers", False),
        ("orders", "promotion_id", "promotions", True),
        ("order_items", "order_id", "orders", False),
        ("order_items", "product_id", "products", False),
        ("payments", "order_id", "orders", False),
        ("shipments", "order_id", "orders", False),
        ("inventory", "product_id", "products", False),
        ("returns", "order_item_id", "order_items", False),
        ("reviews", "customer_id", "customers", False),
        ("reviews", "product_id", "products", False),
    ]
    for table, column, target, nullable in links:
        problems = []
        for row in t[table]:
            value = row[column]
            if value == "":
                if not nullable:
                    problems.append(f"{table}.id={row['id']} has empty {column}")
            elif value not in ids[target]:
                problems.append(f"{table}.id={row['id']} {column}={value} not in {target}")
        report.check(f"{table}.{column} -> {target}.id", problems)


def check_values(report: Report, t) -> None:
    report.section("3. Value formats and fictional data")
    emails = [r["email"] for r in t["customers"]] + [r["contact_email"] for r in t["suppliers"]]
    report.check(
        "all e-mail addresses end with @example.com",
        [e for e in emails if not e.endswith("@example.com")],
    )
    report.check("customer e-mails are unique", len({r["email"] for r in t["customers"]}) == len(t["customers"]), "")
    report.check("phone numbers use the fictional 555-01XX block", [r["phone"] for r in t["customers"] if not PHONE_RE.match(r["phone"])])
    for table, column in (("categories", "name"), ("products", "name"), ("promotions", "code"), ("suppliers", "name")):
        values = [r[column] for r in t[table]]
        report.check(f"{table}.{column} is unique", len(set(values)) == len(values), "")

    money = [
        ("products", "list_price"), ("products", "cost_price"), ("order_items", "unit_price"),
        ("order_items", "discount"), ("payments", "amount"), ("returns", "refund_amount"),
    ]
    problems = [f"{tb}.{col} id={r['id']} value={r[col]!r}" for tb, col in money for r in t[tb] if not MONEY_RE.match(r[col])]
    report.check("money columns are non-negative with exactly two decimals", problems)

    prices = {r["id"]: r for r in t["products"]}
    problems = [f"product {r['id']}" for r in t["products"] if not 0 < dec(r["cost_price"]) < dec(r["list_price"])]
    report.check("cost_price is above zero and below list_price", problems)
    problems = []
    for item in t["order_items"]:
        product = prices[item["product_id"]]
        unit, cost, listed = dec(item["unit_price"]), dec(product["cost_price"]), dec(product["list_price"])
        if not (cost < unit <= listed and unit >= listed * Decimal("0.9")):
            problems.append(f"order_item {item['id']}: unit_price {unit} vs list {listed}, cost {cost}")
    report.check("unit_price is within 10% of list_price and above cost", problems)

    problems = []
    for name, field, allowed in (
        ("orders", "status", ORDER_STATUSES), ("orders", "channel", CHANNELS),
        ("payments", "status", PAYMENT_STATUSES), ("payments", "method", PAYMENT_METHODS),
        ("returns", "reason", RETURN_REASONS),
    ):
        problems += [f"{name}.{field}={r[field]!r}" for r in t[name] if r[field] not in allowed]
    problems += [f"quantity {r['quantity']}" for r in t["order_items"] if not r["quantity"].isdigit() or int(r["quantity"]) < 1]
    problems += [f"rating {r['rating']}" for r in t["reviews"] if r["rating"] not in {"1", "2", "3", "4", "5"}]
    problems += [f"inventory {r['id']}" for r in t["inventory"] if int(r["stock_quantity"]) < 0 or int(r["reorder_level"]) < 0]
    report.check("enumerations, quantities, ratings and stock levels are valid", problems)

    ids = [r["product_id"] for r in t["inventory"]]
    report.check("inventory has exactly one row per product", len(set(ids)) == len(ids) == len(t["products"]), "")


def check_dates(report: Report, t) -> None:
    report.section("4. Dates: range, no future events, logical order")
    ts_columns = [
        ("customers", "created_at"), ("orders", "order_date"), ("payments", "paid_at"),
        ("shipments", "shipped_at"), ("shipments", "delivered_at"), ("returns", "returned_at"),
        ("reviews", "created_at"),
    ]
    problems, bad_format = [], []
    for table, column in ts_columns:
        for row in t[table]:
            value = row[column]
            if value == "":
                continue
            try:
                moment = parse_ts(value)
            except ValueError:
                bad_format.append(f"{table}.{column} id={row['id']} {value!r}")
                continue
            if not DATA_START <= moment <= AS_OF:
                problems.append(f"{table}.{column} id={row['id']} {value} outside 2025-01-01..2026-12-17")
    report.check("timestamps use YYYY-MM-DD HH:MM:SS", bad_format)
    report.check("no timestamp outside 1 Jan 2025 - 17 Dec 2026 (nothing in the future)", problems)
    problems = []
    for row in t["shipments"]:
        parse_ts(row["promised_at"])
        if row["promised_at"] <= row["shipped_at"]:
            problems.append(f"shipment {row['id']}: promised {row['promised_at']} not after shipped")
    report.check("promised delivery is after dispatch (may be in the future)", problems)

    problems = []
    for row in t["promotions"]:
        start, end = row["start_date"], row["end_date"]
        if not "2025-01-01" <= start <= AS_OF.strftime("%Y-%m-%d"):
            problems.append(f"{row['code']}: start {start} outside 2025-01-01..2026-12-17")
        if end < start:
            problems.append(f"{row['code']}: ends before it starts")
        if not 0 < int(row["discount_percent"]) <= 100:
            problems.append(f"{row['code']}: bad discount_percent")
    report.check("promotions start in range and end after they start (end may be in the future)", problems)

    customers = {r["id"]: parse_ts(r["created_at"]) for r in t["customers"]}
    orders = {r["id"]: r for r in t["orders"]}
    promotions = {r["id"]: r for r in t["promotions"]}
    problems = []
    for order in t["orders"]:
        placed = parse_ts(order["order_date"])
        if customers[order["customer_id"]] > placed:
            problems.append(f"order {order['id']} placed before customer signed up")
        promo = promotions.get(order["promotion_id"])
        if promo and not promo["start_date"] <= order["order_date"][:10] <= promo["end_date"]:
            problems.append(f"order {order['id']} used {promo['code']} outside its dates")
    report.check("orders come after the customer signed up and inside promotion windows", problems)

    paid_at: dict[str, datetime] = {}
    problems = []
    by_order = defaultdict(list)
    for p in t["payments"]:
        by_order[p["order_id"]].append(p)
    for order_id, payments in by_order.items():
        placed = parse_ts(orders[order_id]["order_date"])
        failed = [parse_ts(p["paid_at"]) for p in payments if p["status"] == "failed"]
        success = [parse_ts(p["paid_at"]) for p in payments if p["status"] == "paid"]
        if success:
            paid_at[order_id] = success[0]
        if any(ts < placed for ts in failed + success):
            problems.append(f"order {order_id}: payment before the order was placed")
        if success and failed and max(failed) >= success[0]:
            problems.append(f"order {order_id}: failed attempt after the successful payment")
    report.check("payments happen after the order; failed attempts come before the successful one", problems)

    delivered_at: dict[str, datetime] = {}
    problems = []
    for s in t["shipments"]:
        shipped = parse_ts(s["shipped_at"])
        if s["order_id"] not in paid_at or shipped < paid_at[s["order_id"]]:
            problems.append(f"shipment {s['id']}: dispatched before payment")
        if s["delivered_at"]:
            delivered = parse_ts(s["delivered_at"])
            delivered_at[s["order_id"]] = delivered
            if delivered < shipped:
                problems.append(f"shipment {s['id']}: delivered before shipped")
    report.check("dispatch follows payment; delivery follows dispatch", problems)

    items = {r["id"]: r for r in t["order_items"]}
    problems = []
    for r in t["returns"]:
        order_id = items[r["order_item_id"]]["order_id"]
        if order_id not in delivered_at or parse_ts(r["returned_at"]) < delivered_at[order_id]:
            problems.append(f"return {r['id']}: before delivery")
    report.check("returns happen after delivery", problems)


def check_order_consistency(report: Report, t) -> None:
    report.section("5. Order status agrees with payments and shipments")
    payments, shipments = defaultdict(list), defaultdict(list)
    for p in t["payments"]:
        payments[p["order_id"]].append(p)
    for s in t["shipments"]:
        shipments[s["order_id"]].append(s)
    lines = defaultdict(Decimal)
    for item in t["order_items"]:
        lines[item["order_id"]] += dec(item["unit_price"]) * int(item["quantity"]) - dec(item["discount"])

    problems = []
    counts = defaultdict(int)
    for order in t["orders"]:
        oid, status = order["id"], order["status"]
        counts[status] += 1
        paid = [p for p in payments[oid] if p["status"] == "paid"]
        ships = shipments[oid]
        if len(paid) > 1:
            problems.append(f"order {oid}: {len(paid)} successful payments")
        if len(ships) > 1:
            problems.append(f"order {oid}: {len(ships)} shipments")
        if status in ("pending", "cancelled") and (paid or ships):
            problems.append(f"order {oid} is {status} but has a successful payment or shipment")
        if status == "processing" and (len(paid) != 1 or ships):
            problems.append(f"order {oid} is processing but is not exactly paid and unshipped")
        if status == "shipped" and (len(paid) != 1 or len(ships) != 1 or ships[0]["delivered_at"]):
            problems.append(f"order {oid} is shipped but is not paid, dispatched and undelivered")
        if status == "delivered" and (len(paid) != 1 or len(ships) != 1 or not ships[0]["delivered_at"]):
            problems.append(f"order {oid} is delivered but is not paid, dispatched and delivered")
        if paid and dec(paid[0]["amount"]) != lines[oid]:
            problems.append(f"order {oid}: paid {paid[0]['amount']} != item total {lines[oid]}")
        if any(dec(p["amount"]) != lines[oid] for p in payments[oid]):
            problems.append(f"order {oid}: a payment attempt differs from the order total")
    report.check("status vs payments vs shipments", problems, ", ".join(f"{k} {v:,}" for k, v in sorted(counts.items())))
    report.check("every order has at least one item", [o["id"] for o in t["orders"] if lines[o["id"]] <= 0][:5])

    orders, promotions = orders_index(t), promotions_index(t)
    problems = []
    for item in t["order_items"]:
        promo_id = orders[item["order_id"]]["promotion_id"]
        gross = dec(item["unit_price"]) * int(item["quantity"])
        discount = dec(item["discount"])
        if not promo_id and discount != 0:
            problems.append(f"item {item['id']}: discount without a promotion")
        if promo_id:
            pct = int(promotions[promo_id]["discount_percent"])
            expected = (gross * pct / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if discount != expected:
                problems.append(f"item {item['id']}: discount {discount} != {expected}")
    report.check("line discounts equal the promotion percentage (and are zero without one)", problems)


_index_cache: dict[str, dict[str, dict[str, str]]] = {}


def orders_index(t) -> dict[str, dict[str, str]]:
    if "orders" not in _index_cache:
        _index_cache["orders"] = {r["id"]: r for r in t["orders"]}
    return _index_cache["orders"]


def promotions_index(t) -> dict[str, dict[str, str]]:
    if "promotions" not in _index_cache:
        _index_cache["promotions"] = {r["id"]: r for r in t["promotions"]}
    return _index_cache["promotions"]


def check_returns_reviews(report: Report, t) -> None:
    report.section("6. Returns and reviews")
    orders = orders_index(t)
    items = {r["id"]: r for r in t["order_items"]}
    returned_qty, refunded = defaultdict(int), defaultdict(Decimal)
    problems = []
    for r in t["returns"]:
        item = items[r["order_item_id"]]
        qty, line_paid = int(item["quantity"]), dec(item["unit_price"]) * int(item["quantity"]) - dec(item["discount"])
        rq, refund = int(r["quantity"]), dec(r["refund_amount"])
        if orders[item["order_id"]]["status"] != "delivered":
            problems.append(f"return {r['id']}: item's order is not delivered")
        if not 1 <= rq <= qty:
            problems.append(f"return {r['id']}: quantity {rq} outside 1..{qty}")
        if refund <= 0 or refund * qty > line_paid * rq:
            problems.append(f"return {r['id']}: refund {refund} exceeds the amount paid for {rq} unit(s)")
        returned_qty[item["id"]] += rq
        refunded[item["order_id"]] += refund
    problems += [f"item {k}: returned {v} of {items[k]['quantity']}" for k, v in returned_qty.items() if v > int(items[k]["quantity"])]
    report.check("returns: delivered items only, quantity and refund within what was bought and paid", problems)

    paid = {p["order_id"]: dec(p["amount"]) for p in t["payments"] if p["status"] == "paid"}
    report.check(
        "refunds per order never exceed the amount paid",
        [f"order {k}" for k, v in refunded.items() if v > paid.get(k, Decimal(0))],
    )

    received: dict[tuple[str, str], datetime] = {}
    delivered = {s["order_id"]: parse_ts(s["delivered_at"]) for s in t["shipments"] if s["delivered_at"]}
    for item in t["order_items"]:
        order = orders[item["order_id"]]
        if order["status"] == "delivered":
            key = (order["customer_id"], item["product_id"])
            moment = delivered[order["id"]]
            if key not in received or moment < received[key]:
                received[key] = moment
    problems = []
    for r in t["reviews"]:
        key = (r["customer_id"], r["product_id"])
        if key not in received:
            problems.append(f"review {r['id']}: customer never received product {r['product_id']}")
        elif parse_ts(r["created_at"]) < received[key]:
            problems.append(f"review {r['id']}: written before delivery")
    report.check("reviews only from customers who received the product, after delivery", problems)
    keys = [(r["customer_id"], r["product_id"]) for r in t["reviews"]]
    report.check("at most one review per customer and product", len(keys) == len(set(keys)), "")


def net_revenue_by_item(t) -> dict[str, Decimal]:
    """Net revenue per order item id: quantity x unit_price - discount - refunds, delivered orders only."""
    orders = orders_index(t)
    refunds = defaultdict(Decimal)
    for r in t["returns"]:
        refunds[r["order_item_id"]] += dec(r["refund_amount"])
    return {
        item["id"]: dec(item["unit_price"]) * int(item["quantity"]) - dec(item["discount"]) - refunds[item["id"]]
        for item in t["order_items"]
        if orders[item["order_id"]]["status"] == "delivered"
    }


def net_revenue_by_line(t) -> tuple[dict[str, Decimal], dict[str, Decimal]]:
    """Net and pre-refund revenue per delivered order id."""
    items = {r["id"]: r for r in t["order_items"]}
    net, gross = defaultdict(Decimal), defaultdict(Decimal)
    for item_id, value in net_revenue_by_item(t).items():
        item = items[item_id]
        net[item["order_id"]] += value
        gross[item["order_id"]] += dec(item["unit_price"]) * int(item["quantity"]) - dec(item["discount"])
    return net, gross


def check_revenue(report: Report, t) -> None:
    report.section("7. Net revenue (delivered orders, dated by order_date)")
    orders = orders_index(t)
    net, gross = net_revenue_by_line(t)
    paid = {p["order_id"]: dec(p["amount"]) for p in t["payments"] if p["status"] == "paid"}
    report.check(
        "line revenue equals the paid payments for every delivered order",
        [f"order {k}" for k, v in gross.items() if paid.get(k) != v],
    )
    report.check("net revenue is never negative for an order", [f"order {k}" for k, v in net.items() if v < 0])
    by_quarter = defaultdict(Decimal)
    for oid, value in net.items():
        by_quarter[quarter_of(parse_ts(orders[oid]["order_date"]))] += value
    total = sum(net.values(), Decimal(0))
    print(f"        total net revenue ${total:,.2f}")
    for quarter in sorted(by_quarter):
        print(f"        {quarter}: ${by_quarter[quarter]:,.2f}")


def check_realism(report: Report, t) -> None:
    report.section("8. Realism: seasonality, growth, lateness, returns, stock")
    orders = orders_index(t)
    products = {r["id"]: r for r in t["products"]}
    category_names = {r["id"]: r["name"] for r in t["categories"]}

    monthly = defaultdict(int)
    for o in t["orders"]:
        monthly[o["order_date"][:7]] += 1
    problems = []
    for year in (2025,):
        peak = (monthly[f"{year}-11"] + monthly[f"{year}-12"]) / 2
        rest = sum(monthly[f"{year}-{m:02d}"] for m in range(1, 11)) / 10
        if peak < 1.4 * rest:
            problems.append(f"{year}: Nov/Dec average {peak:.0f} orders vs {rest:.0f} for Jan-Oct")
    report.check("Nov-Dec order volume is at least 1.4x the Jan-Oct average (seasonal peak)", problems)

    items = {r["id"]: r for r in t["order_items"]}
    category_revenue = defaultdict(Decimal)
    for item_id, value in net_revenue_by_item(t).items():
        item = items[item_id]
        quarter = quarter_of(parse_ts(orders[item["order_id"]]["order_date"]))
        category_revenue[(category_names[products[item["product_id"]]["category_id"]], quarter)] += value

    def growth(category: str, a: str, b: str) -> float:
        return float(category_revenue[(category, b)] / category_revenue[(category, a)] - 1)

    problems = [c for c in ("Electronics", "Beauty") if growth(c, "2025-Q3", "2026-Q3") <= 0.15]
    problems += [c for c in ("Books", "Office Supplies", "Garden") if growth(c, "2025-Q3", "2026-Q3") >= -0.05]
    report.check("growing (Electronics, Beauty) and declining (Books, Office Supplies, Garden) categories, Q3 2025 -> Q3 2026", problems)

    q3_vs_q2 = sorted(((growth(c, "2026-Q2", "2026-Q3"), c) for c in category_names.values()), reverse=True)
    margin = q3_vs_q2[0][0] - q3_vs_q2[1][0]
    report.check(
        "Q2 -> Q3 2026 has a single clear fastest-growing category (lead of 5+ points)",
        margin >= 0.05,
        f"{q3_vs_q2[0][1]} {q3_vs_q2[0][0]:+.1%}, next {q3_vs_q2[1][1]} {q3_vs_q2[1][0]:+.1%}",
    )

    late, total_delivered, peak_late, peak_total = 0, 0, 0, 0
    for s in t["shipments"]:
        if not s["delivered_at"]:
            continue
        is_late = s["delivered_at"] > s["promised_at"]
        total_delivered += 1
        late += is_late
        shipped = s["shipped_at"]
        if shipped[5:10] >= "11-20" or shipped[5:7] == "12" or shipped[5:10] <= "01-05":
            peak_total += 1
            peak_late += is_late
    rate, peak_rate = late / total_delivered, peak_late / peak_total
    report.check("late deliveries are 8-25% overall", 0.08 <= rate <= 0.25, f"{rate:.1%}")
    report.check("late deliveries are far more common in the holiday peak", peak_rate >= 1.5 * ((late - peak_late) / (total_delivered - peak_total)), f"peak {peak_rate:.1%}")

    units, returned = defaultdict(int), defaultdict(int)
    for item in t["order_items"]:
        if orders[item["order_id"]]["status"] == "delivered":
            units[category_names[products[item["product_id"]]["category_id"]]] += int(item["quantity"])
    for r in t["returns"]:
        returned[category_names[products[items[r["order_item_id"]]["product_id"]]["category_id"]]] += int(r["quantity"])
    rates = sorted(((returned[c] / units[c], c) for c in units), reverse=True)
    median = rates[len(rates) // 2][0]
    top_two = {rates[0][1], rates[1][1]}
    report.check(
        "Shoes and Clothing have the highest return rates (1.5x+ the median category)",
        top_two == {"Shoes", "Clothing"} and rates[1][0] >= 1.5 * median,
        ", ".join(f"{c} {r:.1%}" for r, c in rates[:3]),
    )

    failed_then_paid = 0
    by_order = defaultdict(set)
    for p in t["payments"]:
        by_order[p["order_id"]].add(p["status"])
    failed_then_paid = sum(1 for s in by_order.values() if s == {"failed", "paid"})
    share = failed_then_paid / len(t["orders"])
    report.check("some orders have a failed payment followed by a successful one (3-12%)", 0.03 <= share <= 0.12, f"{failed_then_paid:,} orders, {share:.1%}")
    cancelled_failed = sum(1 for o in t["orders"] if o["status"] == "cancelled" and by_order[o["id"]] == {"failed"})
    report.check("some cancelled orders have only failed payments", cancelled_failed > 0, f"{cancelled_failed:,} orders")

    q3_units = defaultdict(int)
    for item in t["order_items"]:
        o = orders[item["order_id"]]
        if o["status"] == "delivered" and "2026-07-01" <= o["order_date"][:10] <= "2026-09-30":
            q3_units[item["product_id"]] += int(item["quantity"])
    ranking = sorted(q3_units.items(), key=lambda kv: (-kv[1], int(kv[0])))
    inventory = {r["product_id"]: r for r in t["inventory"]}
    low_best = [pid for pid, _ in ranking[:20] if int(inventory[pid]["stock_quantity"]) < int(inventory[pid]["reorder_level"])]
    report.check("several top-20 best sellers (Q3 2026 units) are below their reorder level", len(low_best) >= 5, f"{len(low_best)} of 20")
    report.check("no tie between the 20th and 21st best seller", ranking[19][1] != ranking[20][1], f"{ranking[19][1]} vs {ranking[20][1]} units")


def main() -> None:
    tables = load()
    report = Report()
    steps: list[Callable[[Report, dict], None]] = [
        check_structure, check_foreign_keys, check_values, check_dates,
        check_order_consistency, check_returns_reviews, check_revenue, check_realism,
    ]
    for step in steps:
        step(report, tables)
    print(f"\n{report.checks - report.failures}/{report.checks} checks passed")
    if report.failures:
        print(f"{report.failures} check(s) FAILED")
        sys.exit(1)
    print("All checks passed.")


if __name__ == "__main__":
    main()
