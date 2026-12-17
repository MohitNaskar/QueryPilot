"""Shared constants and CSV helpers for the QueryPilot sample data scripts."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent
CSV_DIR = DATA_DIR / "csv"

SEED = 20261217

# The data set ends at the end of 17 Dec 2026; nothing may happen after this moment
# (except promised delivery dates and promotion end dates).
DATA_START = datetime(2025, 1, 1, 0, 0, 0)
AS_OF = datetime(2026, 12, 17, 23, 59, 59)

TS_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"

# Column order of every CSV. The first column is always the integer primary key.
TABLE_COLUMNS: dict[str, list[str]] = {
    "customers": ["id", "full_name", "email", "phone", "country", "created_at"],
    "categories": ["id", "name"],
    "suppliers": ["id", "name", "country", "contact_email"],
    "products": ["id", "name", "category_id", "supplier_id", "list_price", "cost_price"],
    "promotions": ["id", "code", "discount_percent", "start_date", "end_date"],
    "orders": ["id", "customer_id", "promotion_id", "order_date", "status", "channel"],
    "order_items": ["id", "order_id", "product_id", "quantity", "unit_price", "discount"],
    "payments": ["id", "order_id", "method", "status", "amount", "paid_at"],
    "shipments": ["id", "order_id", "carrier", "promised_at", "shipped_at", "delivered_at"],
    "inventory": ["id", "product_id", "stock_quantity", "reorder_level"],
    "returns": ["id", "order_item_id", "quantity", "reason", "refund_amount", "returned_at"],
    "reviews": ["id", "customer_id", "product_id", "rating", "comment", "created_at"],
}


def read_table(name: str) -> list[dict[str, str]]:
    """Read one CSV as a list of string dictionaries."""
    path = CSV_DIR / f"{name}.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def parse_ts(value: str) -> datetime:
    return datetime.strptime(value, TS_FORMAT)
