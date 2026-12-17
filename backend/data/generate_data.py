"""Generate the QueryPilot sample company data as CSV files.

Fake data only. A fixed seed makes every run produce byte-identical files.

    python backend/data/generate_data.py

Money is always handled as Decimal with two decimal places (one currency, USD).
"""

from __future__ import annotations

import bisect
import csv
import random
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Any

from faker import Faker

from common import AS_OF, CSV_DIR, DATA_START, SEED, TABLE_COLUMNS, TS_FORMAT

N_CUSTOMERS = 2000
N_SUPPLIERS = 40
N_ORDERS = 20000
LAUNCH_DAY_CUSTOMERS = 60

CENT = Decimal("0.01")
START_DATE = DATA_START.date()
DAYS = [START_DATE + timedelta(days=i) for i in range((AS_OF.date() - START_DATE).days + 1)]

rng = random.Random(SEED)
Faker.seed(SEED)


def q2(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def q2_down(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_DOWN)


def pick(options: list[Any], weights: list[float]) -> Any:
    return rng.choices(options, weights=weights, k=1)[0]


def fmt_ts(value: datetime | None) -> str:
    return value.strftime(TS_FORMAT) if value else ""


def months_since_start(day: date) -> float:
    return (day - START_DATE).days / 30.44


# ---------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------

CUSTOMER_COUNTRIES = [
    ("United States", "en_US", 40),
    ("United Kingdom", "en_GB", 12),
    ("Germany", "de_DE", 9),
    ("France", "fr_FR", 7),
    ("Canada", "en_CA", 7),
    ("Australia", "en_AU", 6),
    ("Netherlands", "nl_NL", 4),
    ("Spain", "es_ES", 4),
    ("India", "en_IN", 4),
    ("Brazil", "pt_BR", 3),
    ("Ireland", "en_IE", 2),
    ("Sweden", "sv_SE", 2),
]

SUPPLIER_COUNTRIES = [
    ("China", 30),
    ("United States", 14),
    ("Germany", 10),
    ("Vietnam", 8),
    ("India", 8),
    ("Italy", 6),
    ("Turkey", 6),
    ("Poland", 6),
    ("Mexico", 6),
    ("Portugal", 6),
]

# name, base unit-demand weight, monthly drift, seasonal multiplier per month (Jan..Dec),
# price range, cost-to-list ratio, item return rate, product types
CATEGORIES: list[dict[str, Any]] = [
    {
        "name": "Electronics",
        "base": 0.8,
        "drift": 0.03,
        "season": [1.0, 0.9, 0.9, 0.95, 0.95, 1.0, 1.25, 1.0, 1.0, 1.1, 2.0, 1.7],
        "price": (19, 649),
        "cost_ratio": 0.78,
        "return_rate": 0.08,
        "types": [
            "Wireless Earbuds", "Bluetooth Speaker", "Smartwatch", "USB-C Charger",
            "Portable Power Bank", "Mechanical Keyboard", "Wireless Mouse", "Webcam",
            "Portable SSD", "Noise-Cancelling Headphones",
        ],
    },
    {
        "name": "Home & Kitchen",
        "base": 1.2,
        "drift": 0.005,
        "season": [1.0, 0.9, 0.95, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.05, 1.4, 1.4],
        "price": (12, 220),
        "cost_ratio": 0.60,
        "return_rate": 0.05,
        "types": [
            "Air Fryer", "Blender", "Coffee Maker", "Cast Iron Skillet", "Knife Set",
            "Vacuum Cleaner", "Electric Kettle", "Bedding Set", "Storage Containers", "Table Lamp",
        ],
    },
    {
        "name": "Clothing",
        "base": 1.3,
        "drift": 0.0,
        "season": [0.85, 0.9, 1.1, 1.25, 1.2, 1.0, 0.95, 1.0, 1.1, 1.2, 1.5, 1.3],
        "price": (14, 140),
        "cost_ratio": 0.42,
        "return_rate": 0.15,
        "types": [
            "Cotton T-Shirt", "Denim Jacket", "Hooded Sweatshirt", "Slim Fit Jeans", "Wool Sweater",
            "Rain Jacket", "Linen Shirt", "Yoga Leggings", "Summer Dress", "Fleece Vest",
        ],
    },
    {
        "name": "Shoes",
        "base": 0.8,
        "drift": -0.005,
        "season": [0.85, 0.9, 1.1, 1.2, 1.2, 1.0, 0.95, 1.0, 1.1, 1.2, 1.5, 1.2],
        "price": (35, 190),
        "cost_ratio": 0.48,
        "return_rate": 0.18,
        "types": [
            "Running Shoes", "Leather Boots", "Canvas Sneakers", "Trail Shoes", "Sandals",
            "Loafers", "Hiking Boots", "Slippers", "Court Shoes", "Winter Boots",
        ],
    },
    {
        "name": "Beauty",
        "base": 1.0,
        "drift": 0.04,
        "season": [1.0, 1.25, 1.0, 1.0, 1.25, 1.0, 1.0, 1.0, 1.0, 1.0, 1.5, 1.6],
        "price": (6, 85),
        "cost_ratio": 0.35,
        "return_rate": 0.04,
        "types": [
            "Face Moisturizer", "Vitamin C Serum", "Sunscreen SPF 50", "Shampoo", "Lip Balm Set",
            "Hair Dryer", "Body Lotion", "Facial Cleanser", "Electric Toothbrush", "Perfume Spray",
        ],
    },
    {
        "name": "Sports & Outdoors",
        "base": 1.0,
        "drift": 0.025,
        "season": [1.4, 1.0, 1.0, 1.05, 1.2, 1.5, 1.5, 1.5, 1.2, 0.9, 0.9, 0.8],
        "price": (10, 260),
        "cost_ratio": 0.55,
        "return_rate": 0.07,
        "types": [
            "Yoga Mat", "Adjustable Dumbbells", "Camping Tent", "Sleeping Bag", "Water Bottle",
            "Resistance Bands", "Hiking Backpack", "Cycling Helmet", "Football", "Fitness Tracker",
        ],
    },
    {
        "name": "Books",
        "base": 1.1,
        "drift": -0.05,
        "season": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.05, 1.25, 1.1, 1.0, 1.3, 1.3],
        "price": (7, 42),
        "cost_ratio": 0.62,
        "return_rate": 0.02,
        "types": [
            "Mystery Novel", "Cookbook", "Science Fiction Novel", "Biography", "History Paperback",
            "Travel Guide", "Self-Help Book", "Picture Book", "Graphic Novel", "Business Handbook",
        ],
    },
    {
        "name": "Toys & Games",
        "base": 0.9,
        "drift": 0.01,
        "season": [0.7, 0.7, 0.75, 0.8, 0.8, 0.8, 0.85, 0.85, 0.9, 1.2, 2.4, 3.2],
        "price": (8, 95),
        "cost_ratio": 0.52,
        "return_rate": 0.05,
        "types": [
            "Building Blocks Set", "Board Game", "Jigsaw Puzzle", "Remote Control Car", "Plush Bear",
            "Art Craft Kit", "Card Game", "Science Experiment Kit", "Wooden Train Set", "Doll House",
        ],
    },
    {
        "name": "Garden",
        "base": 0.8,
        "drift": -0.04,
        "season": [0.5, 0.6, 1.3, 1.9, 2.0, 1.6, 1.2, 0.7, 0.5, 0.4, 0.3, 0.3],
        "price": (9, 180),
        "cost_ratio": 0.50,
        "return_rate": 0.04,
        "types": [
            "Garden Hose", "Pruning Shears", "Raised Planter Bed", "Flower Seeds Pack", "Watering Can",
            "Solar Lights", "Compost Bin", "Garden Gloves", "Lawn Sprinkler", "Patio Chair",
        ],
    },
    {
        "name": "Office Supplies",
        "base": 1.0,
        "drift": -0.045,
        "season": [1.3, 1.0, 1.0, 1.0, 1.0, 1.0, 1.2, 2.1, 2.0, 1.0, 1.0, 0.9],
        "price": (3, 120),
        "cost_ratio": 0.58,
        "return_rate": 0.02,
        "types": [
            "Notebook Pack", "Gel Pen Set", "Desk Organizer", "Stapler", "Printer Paper Ream",
            "Sticky Notes", "Whiteboard", "Ergonomic Seat Cushion", "Binder Set", "Label Maker",
        ],
    },
]
PRODUCT_PREFIXES = ["Classic", "Premium", "Essential"]
PRODUCTS_PER_CATEGORY = 30

# Promotions: code, percent, start, end. WELCOME10 only applies to a customer's first order.
PROMOTIONS = [
    ("WELCOME10", 10, "2025-01-01", "2026-12-31"),
    ("NEWYEAR25", 15, "2025-01-01", "2025-01-14"),
    ("SPRING25", 12, "2025-03-20", "2025-04-10"),
    ("SUMMER25", 20, "2025-06-20", "2025-07-15"),
    ("BACKTOSCHOOL25", 15, "2025-08-15", "2025-09-10"),
    ("BLACKFRIDAY25", 25, "2025-11-24", "2025-12-02"),
    ("HOLIDAY25", 15, "2025-12-10", "2025-12-24"),
    ("NEWYEAR26", 15, "2026-01-01", "2026-01-14"),
    ("SPRING26", 12, "2026-03-20", "2026-04-10"),
    ("SUMMER26", 20, "2026-06-20", "2026-07-15"),
    ("BACKTOSCHOOL26", 15, "2026-08-15", "2026-09-10"),
    ("BLACKFRIDAY26", 25, "2026-11-23", "2026-12-01"),
    ("CYBERWEEK26", 20, "2026-11-30", "2026-12-07"),
    ("HOLIDAY26", 15, "2026-12-08", "2026-12-31"),
    ("WINTER26", 10, "2026-12-01", "2027-01-31"),
]
PROMO_USE_RATE = 0.35
WELCOME_USE_RATE = 0.6

CHANNELS = ["web", "mobile_app", "marketplace", "call_center"]
PAYMENT_METHODS = ["credit_card", "debit_card", "paypal", "bank_transfer", "gift_card"]
PAYMENT_METHOD_WEIGHTS = [45, 20, 20, 8, 7]
CARD_LIKE_METHODS = ["credit_card", "debit_card", "paypal"]

# carrier, share of shipments, base probability of a late delivery
CARRIERS = [
    ("SwiftShip", 30, 0.22),
    ("NorthStar Freight", 25, 0.08),
    ("BlueLine Express", 30, 0.11),
    ("GreenPost", 15, 0.15),
]

CANCEL_RATE = 0.04
HOUR_WEIGHTS = [1, 1, 1, 1, 1, 2, 3, 4, 5, 6, 6, 6, 7, 6, 6, 6, 6, 7, 8, 9, 9, 7, 4, 2]
ITEM_COUNT_WEIGHTS = [30, 27, 20, 12, 7, 4]
QUANTITY_WEIGHTS = [62, 22, 10, 4, 2]

# One supplier ships noticeably more faulty goods than the others.
FAULTY_SUPPLIER_ID = 7
FAULTY_SUPPLIER_RETURN_FACTOR = 2.2
LATE_RETURN_FACTOR = 1.7
REVIEW_RATE = 0.11
LOW_STOCK_BEST_SELLERS = 7
LOW_STOCK_OTHER_PRODUCTS = 10
BEST_SELLER_COUNT = 20
Q3_START = datetime(2026, 7, 1)
Q4_START = datetime(2026, 10, 1)

POSITIVE_COMMENTS = [
    "Great quality and exactly as described.",
    "Very happy with this purchase.",
    "Works perfectly, would buy again.",
    "Excellent value for the price.",
    "Arrived well packaged and does the job.",
]
NEUTRAL_COMMENTS = [
    "Decent product, nothing special.",
    "Okay for the price, but I expected a bit more.",
    "Does what it says, build quality is average.",
]
NEGATIVE_COMMENTS = [
    "Not as described and I am disappointed.",
    "Poor quality, it stopped working quickly.",
    "Would not recommend, it feels cheap.",
    "Did not meet my expectations at all.",
]
LATE_COMMENTS = [
    "Product is fine but delivery took much longer than promised.",
    "Arrived late, which was frustrating.",
]
RETURN_COMMENTS = [
    "Had to send it back.",
    "Returned it and asked for a refund.",
]


# ---------------------------------------------------------------------------
# Time model: how orders and demand are spread over 2025-01-01 .. 2026-12-17
# ---------------------------------------------------------------------------

MONTH_VOLUME = {1: 0.9, 2: 0.85, 3: 0.95, 4: 0.95, 5: 1.0, 6: 1.0,
                7: 1.05, 8: 1.0, 9: 0.95, 10: 1.0, 11: 1.9, 12: 1.7}
WEEKDAY_VOLUME = [1.0, 0.95, 0.95, 1.0, 1.05, 1.1, 1.15]  # Monday first
SALES_SPIKES = {
    date(2025, 11, 28): 2.4, date(2025, 12, 1): 1.8,
    date(2026, 11, 27): 2.4, date(2026, 11, 30): 1.8,
}


def day_weight(day: date) -> float:
    weight = MONTH_VOLUME[day.month] * WEEKDAY_VOLUME[day.weekday()]
    weight *= 1 + 0.015 * months_since_start(day)  # the business grows over time
    return weight * SALES_SPIKES.get(day, 1.0)


DAY_WEIGHTS = [day_weight(day) for day in DAYS]


def category_weights(day: date) -> list[float]:
    t = months_since_start(day)
    return [
        c["base"] * pow(2.718281828, c["drift"] * t) * c["season"][day.month - 1]
        for c in CATEGORIES
    ]


def cumulative(values: list[float]) -> list[float]:
    total, out = 0.0, []
    for value in values:
        total += value
        out.append(total)
    return out


DAY_CATEGORY_CUM = [cumulative(category_weights(day)) for day in DAYS]


def random_timestamp(day: date) -> datetime:
    hour = pick(list(range(24)), HOUR_WEIGHTS)
    return datetime.combine(day, time()) + timedelta(seconds=hour * 3600 + rng.randrange(3600))


# ---------------------------------------------------------------------------
# Table builders
# ---------------------------------------------------------------------------


def ascii_slug(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", ".", folded.lower()).strip(".")


def build_customers() -> list[dict[str, Any]]:
    fakers = {locale: Faker(locale) for _, locale, _ in CUSTOMER_COUNTRIES}
    created: list[datetime] = []
    for i in range(N_CUSTOMERS):
        if i == 0:
            created.append(DATA_START)
        elif i < LAUNCH_DAY_CUSTOMERS:  # launch-day cohort, so early orders have customers
            created.append(DATA_START + timedelta(seconds=rng.randrange(6 * 3600)))
        else:
            day = DAYS[pick(list(range(len(DAYS))), DAY_WEIGHTS)]
            created.append(datetime.combine(day, time()) + timedelta(seconds=rng.randrange(86400)))
    created.sort()

    customers = []
    for idx, created_at in enumerate(created, start=1):
        country, locale, _ = pick(CUSTOMER_COUNTRIES, [c[2] for c in CUSTOMER_COUNTRIES])
        faker = fakers[locale]
        first, last = faker.first_name(), faker.last_name()
        customers.append(
            {
                "id": idx,
                "full_name": f"{first} {last}",
                "email": f"{ascii_slug(first)}.{ascii_slug(last)}.{idx}@example.com",
                # 555-01XX is the block reserved for fictional North American numbers
                "phone": f"+1-{rng.choice([212, 303, 415, 512, 617, 702, 818, 919])}-555-01{rng.randrange(100):02d}",
                "country": country,
                "created_at": fmt_ts(created_at),
                "_created": created_at,
            }
        )
    return customers


def build_suppliers() -> list[dict[str, Any]]:
    faker = Faker("en_US")
    suppliers, used = [], set()
    while len(suppliers) < N_SUPPLIERS:
        name = faker.company()
        if name in used:
            continue
        used.add(name)
        country = pick([c[0] for c in SUPPLIER_COUNTRIES], [c[1] for c in SUPPLIER_COUNTRIES])
        suppliers.append(
            {
                "id": len(suppliers) + 1,
                "name": name,
                "country": country,
                "contact_email": f"{ascii_slug(name)}.sales@example.com",
            }
        )
    return suppliers


def build_products() -> list[dict[str, Any]]:
    supplier_ids = list(range(1, N_SUPPLIERS + 1))
    rng.shuffle(supplier_ids)  # every supplier gets at least one product
    products = []
    for cat_idx, category in enumerate(CATEGORIES, start=1):
        low, high = category["price"]
        names = [f"{prefix} {kind}" for prefix in PRODUCT_PREFIXES for kind in category["types"]]
        rng.shuffle(names)
        for name in names:
            idx = len(products)
            price = low * (high / low) ** (rng.random() ** 1.5)
            list_price = Decimal(max(int(price), 2)) - Decimal("0.01")
            ratio = min(category["cost_ratio"] * rng.uniform(0.9, 1.1), 0.8)
            cost_price = q2(list_price * Decimal(str(round(ratio, 4))))
            # About 40% of products had a price increase on 1 Jan 2026
            previous = list_price
            if rng.random() < 0.4:
                previous = q2(list_price / Decimal(str(round(rng.uniform(1.03, 1.08), 3))))
            products.append(
                {
                    "id": idx + 1,
                    "name": name,
                    "category_id": cat_idx,
                    "supplier_id": supplier_ids[idx] if idx < N_SUPPLIERS else rng.randint(1, N_SUPPLIERS),
                    "list_price": list_price,
                    "cost_price": cost_price,
                    "_price_2025": previous,
                    "_popularity": min(rng.paretovariate(2.0), 8.0),
                }
            )
    return products


def build_promotions() -> list[dict[str, Any]]:
    return [
        {"id": i, "code": code, "discount_percent": pct, "start_date": start, "end_date": end}
        for i, (code, pct, start, end) in enumerate(PROMOTIONS, start=1)
    ]


# ---------------------------------------------------------------------------
# Orders, items, payments and shipments
# ---------------------------------------------------------------------------


def build_orders(customers, products, promotions):
    category_products: list[list[dict[str, Any]]] = [[] for _ in CATEGORIES]
    for product in products:
        category_products[product["category_id"] - 1].append(product)
    product_cum = [cumulative([p["_popularity"] for p in group]) for group in category_products]

    promo_windows = [
        (p["id"], date.fromisoformat(p["start_date"]), date.fromisoformat(p["end_date"]), p["discount_percent"])
        for p in promotions
    ]

    customer_created = [c["_created"] for c in customers]
    customer_cum = cumulative([min(rng.paretovariate(2.2), 15.0) for _ in customers])

    order_days = rng.choices(range(len(DAYS)), weights=DAY_WEIGHTS, k=N_ORDERS)
    order_times = sorted(random_timestamp(DAYS[i]) for i in order_days)

    orders, items, payments, shipments = [], [], [], []
    seen_customers: set[int] = set()

    for order_id, placed_at in enumerate(order_times, start=1):
        day = placed_at.date()
        day_idx = (day - START_DATE).days

        eligible = bisect.bisect_right(customer_created, placed_at)
        pool = customer_cum[eligible - 1]
        customer_idx = min(bisect.bisect_right(customer_cum, rng.random() * pool), eligible - 1)
        customer = customers[customer_idx]
        first_order = customer["id"] not in seen_customers
        seen_customers.add(customer["id"])

        promotion_id, percent = None, Decimal(0)
        if first_order and rng.random() < WELCOME_USE_RATE:
            promotion_id, percent = 1, Decimal(promo_windows[0][3])
        else:
            active = [w for w in promo_windows[1:] if w[1] <= day <= w[2]]
            if active and rng.random() < PROMO_USE_RATE:
                window = rng.choice(active)
                promotion_id, percent = window[0], Decimal(window[3])

        n_items = pick([1, 2, 3, 4, 5, 6], ITEM_COUNT_WEIGHTS)
        chosen: list[dict[str, Any]] = []
        for _ in range(n_items * 4):
            if len(chosen) == n_items:
                break
            cat_cum = DAY_CATEGORY_CUM[day_idx]
            cat_idx = bisect.bisect_right(cat_cum, rng.random() * cat_cum[-1])
            group, cum = category_products[cat_idx], product_cum[cat_idx]
            product = group[min(bisect.bisect_right(cum, rng.random() * cum[-1]), len(group) - 1)]
            if product not in chosen:
                chosen.append(product)

        order_total = Decimal(0)
        for product in chosen:
            quantity = pick([1, 2, 3, 4, 5], QUANTITY_WEIGHTS)
            unit_price = product["list_price"] if placed_at.year >= 2026 else product["_price_2025"]
            gross = unit_price * quantity
            discount = q2(gross * percent / 100) if promotion_id else Decimal("0.00")
            order_total += gross - discount
            items.append(
                {
                    "id": len(items) + 1,
                    "order_id": order_id,
                    "product_id": product["id"],
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "discount": discount,
                }
            )

        status, order_payments, shipment = simulate_fulfilment(placed_at, order_total)
        for entry in order_payments:
            payments.append({"id": len(payments) + 1, "order_id": order_id, **entry})
        if shipment:
            shipments.append({"id": len(shipments) + 1, "order_id": order_id, **shipment})

        month_t = months_since_start(day) / 23.5
        channel = pick(CHANNELS, [55 - 15 * month_t, 25 + 15 * month_t, 15, 5])
        orders.append(
            {
                "id": order_id,
                "customer_id": customer["id"],
                "promotion_id": promotion_id,
                "order_date": placed_at,
                "status": status,
                "channel": channel,
            }
        )
    return orders, items, payments, shipments


def simulate_fulfilment(placed_at: datetime, total: Decimal):
    """Return (order status, payment attempts, shipment) for one order."""
    attempts: list[dict[str, Any]] = []
    clock = placed_at

    def add_failed(count: int) -> None:
        nonlocal clock
        for _ in range(count):
            clock += timedelta(seconds=rng.randint(60, 900))
            attempts.append(
                {"method": rng.choice(CARD_LIKE_METHODS), "status": "failed", "amount": total, "paid_at": clock}
            )

    if rng.random() < CANCEL_RATE:
        if rng.random() < 0.6:
            add_failed(pick([1, 2], [75, 25]))
        return "cancelled", visible(attempts), None

    method = pick(PAYMENT_METHODS, PAYMENT_METHOD_WEIGHTS)
    if method != "bank_transfer":
        add_failed(pick([0, 1, 2], [93, 6, 1]))
    if method == "bank_transfer":
        delay = rng.randint(6 * 3600, 72 * 3600)
    elif method == "gift_card":
        delay = rng.randint(30, 300)
    else:
        delay = rng.randint(30, 900)
    paid_at = clock + timedelta(seconds=delay)
    attempts.append({"method": method, "status": "paid", "amount": total, "paid_at": paid_at})

    if paid_at > AS_OF:
        return "pending", visible(attempts), None

    shipped_at = paid_at + timedelta(seconds=rng.randint(4 * 3600, 36 * 3600))
    if shipped_at > AS_OF:
        return "processing", visible(attempts), None

    carrier = pick([c[0] for c in CARRIERS], [c[1] for c in CARRIERS])
    late_probability = next(c[2] for c in CARRIERS if c[0] == carrier)
    if is_peak_season(shipped_at):
        late_probability = min(late_probability * 2.0, 0.6)
    promised_at = paid_at + timedelta(days=rng.randint(3, 6))
    if rng.random() < late_probability:
        delivered_at = promised_at + timedelta(seconds=rng.randint(8 * 3600, 5 * 86400))
    else:
        window = int((promised_at - shipped_at).total_seconds())
        delivered_at = shipped_at + timedelta(seconds=rng.randint(86400, window))

    shipment = {
        "carrier": carrier,
        "promised_at": promised_at,
        "shipped_at": shipped_at,
        "delivered_at": delivered_at if delivered_at <= AS_OF else None,
    }
    return ("delivered" if delivered_at <= AS_OF else "shipped"), visible(attempts), shipment


def visible(attempts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop any payment attempt that would happen after the data cut-off."""
    return [a for a in attempts if a["paid_at"] <= AS_OF]


def is_peak_season(moment: datetime) -> bool:
    return (moment.month == 11 and moment.day >= 20) or moment.month == 12 or (moment.month == 1 and moment.day <= 5)


# ---------------------------------------------------------------------------
# Returns, reviews and inventory
# ---------------------------------------------------------------------------


def build_returns(orders, items, products, shipments):
    shipment_by_order = {s["order_id"]: s for s in shipments}
    returns = []
    for item in items:
        order = orders[item["order_id"] - 1]
        if order["status"] != "delivered":
            continue
        product = products[item["product_id"] - 1]
        category = CATEGORIES[product["category_id"] - 1]
        shipment = shipment_by_order[order["id"]]
        late = shipment["delivered_at"] > shipment["promised_at"]

        rate = category["return_rate"]
        if product["supplier_id"] == FAULTY_SUPPLIER_ID:
            rate *= FAULTY_SUPPLIER_RETURN_FACTOR
        if late:
            rate *= LATE_RETURN_FACTOR
        if rng.random() >= rate:
            continue

        returned_at = shipment["delivered_at"] + timedelta(seconds=rng.randint(86400, 28 * 86400))
        if returned_at > AS_OF:
            continue

        quantity = item["quantity"]
        returned_quantity = quantity if rng.random() < 0.75 else rng.randint(1, quantity)
        reason = return_reason(category["name"], late)
        line_paid = item["unit_price"] * quantity - item["discount"]
        if returned_quantity == quantity:
            refund = line_paid
        else:
            refund = q2_down(line_paid * returned_quantity / quantity)
        if reason == "changed_mind":  # restocking fee
            refund = q2_down(refund * Decimal("0.9"))
        returns.append(
            {
                "id": len(returns) + 1,
                "order_item_id": item["id"],
                "quantity": returned_quantity,
                "reason": reason,
                "refund_amount": refund,
                "returned_at": returned_at,
            }
        )
    return returns


def return_reason(category_name: str, late: bool) -> str:
    if late and rng.random() < 0.35:
        return "arrived_late"
    if category_name in ("Clothing", "Shoes"):
        weights = {"wrong_size": 50, "changed_mind": 20, "not_as_described": 15, "defective": 10, "damaged_in_transit": 5}
    elif category_name == "Electronics":
        weights = {"defective": 45, "changed_mind": 20, "not_as_described": 20, "damaged_in_transit": 15}
    else:
        weights = {"defective": 25, "not_as_described": 25, "changed_mind": 30, "damaged_in_transit": 20}
    return pick(list(weights), list(weights.values()))


def build_reviews(orders, items, products, shipments, returns):
    shipment_by_order = {s["order_id"]: s for s in shipments}
    returned_items = {r["order_item_id"] for r in returns}
    defective_products = set(rng.sample(range(1, len(products) + 1), 6))
    quality = {}
    for product in products:
        base = 2.6 if product["id"] in defective_products else rng.gauss(4.2, 0.35)
        if CATEGORIES[product["category_id"] - 1]["name"] in ("Electronics", "Clothing", "Shoes"):
            base -= 0.12
        quality[product["id"]] = base

    reviews, seen = [], set()
    for item in items:
        order = orders[item["order_id"] - 1]
        if order["status"] != "delivered" or rng.random() >= REVIEW_RATE:
            continue
        key = (order["customer_id"], item["product_id"])
        if key in seen:
            continue
        shipment = shipment_by_order[order["id"]]
        created_at = shipment["delivered_at"] + timedelta(seconds=rng.randint(86400, 20 * 86400))
        if created_at > AS_OF:
            continue
        late = shipment["delivered_at"] > shipment["promised_at"]
        returned = item["id"] in returned_items
        score = quality[item["product_id"]] - (0.6 if late else 0) - (0.8 if returned else 0)
        rating = int(min(5, max(1, round(rng.gauss(score, 0.8)))))
        seen.add(key)
        reviews.append(
            {
                "id": len(reviews) + 1,
                "customer_id": order["customer_id"],
                "product_id": item["product_id"],
                "rating": rating,
                "comment": review_comment(rating, late, returned),
                "created_at": created_at,
            }
        )
    return reviews


def review_comment(rating: int, late: bool, returned: bool) -> str:
    if returned and rating <= 3:
        return rng.choice(RETURN_COMMENTS)
    if late and rating <= 4 and rng.random() < 0.6:
        return rng.choice(LATE_COMMENTS)
    if rating >= 4:
        return rng.choice(POSITIVE_COMMENTS)
    if rating == 3:
        return rng.choice(NEUTRAL_COMMENTS)
    return rng.choice(NEGATIVE_COMMENTS)


def build_inventory(orders, items, products):
    delivered_q3 = {o["id"] for o in orders if o["status"] == "delivered" and Q3_START <= o["order_date"] < Q4_START}
    units: dict[int, int] = {p["id"]: 0 for p in products}
    for item in items:
        if item["order_id"] in delivered_q3:
            units[item["product_id"]] += item["quantity"]

    ranking = sorted(units, key=lambda pid: (-units[pid], pid))
    best_sellers = ranking[:BEST_SELLER_COUNT]
    low_best = set(rng.sample(best_sellers, LOW_STOCK_BEST_SELLERS))
    others = [pid for pid in ranking[BEST_SELLER_COUNT:]]
    low_other = set(rng.sample(others, LOW_STOCK_OTHER_PRODUCTS))

    inventory = []
    for product in products:
        pid = product["id"]
        monthly = units[pid] / 3
        reorder = max(10, round(monthly * 0.6))
        if pid in low_best or pid in low_other:
            stock = rng.randint(0, reorder - 1)
        else:
            stock = reorder + max(5, round(monthly * rng.uniform(0.8, 3.0)))
        inventory.append({"id": pid, "product_id": pid, "stock_quantity": stock, "reorder_level": reorder})
    return inventory


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def to_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return fmt_ts(value)
    if isinstance(value, Decimal):
        return format(value.quantize(CENT), "f")
    return str(value)


def write_table(name: str, rows: list[dict[str, Any]]) -> None:
    columns = TABLE_COLUMNS[name]
    with (CSV_DIR / f"{name}.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow([to_cell(row[column]) for column in columns])


def main() -> None:
    CSV_DIR.mkdir(parents=True, exist_ok=True)

    customers = build_customers()
    suppliers = build_suppliers()
    products = build_products()
    promotions = build_promotions()
    orders, items, payments, shipments = build_orders(customers, products, promotions)
    returns = build_returns(orders, items, products, shipments)
    reviews = build_reviews(orders, items, products, shipments, returns)
    inventory = build_inventory(orders, items, products)
    categories = [{"id": i, "name": c["name"]} for i, c in enumerate(CATEGORIES, start=1)]

    tables = {
        "customers": customers,
        "categories": categories,
        "suppliers": suppliers,
        "products": products,
        "promotions": promotions,
        "orders": orders,
        "order_items": items,
        "payments": payments,
        "shipments": shipments,
        "inventory": inventory,
        "returns": returns,
        "reviews": reviews,
    }
    for name, rows in tables.items():
        write_table(name, rows)
        print(f"{name:<12} {len(rows):>7,} rows")
    print(f"\nWrote {len(tables)} CSV files to {CSV_DIR}")


if __name__ == "__main__":
    main()
