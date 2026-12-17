"""SQLAlchemy models for the shop_analytics database (the sample company data).

Money is NUMERIC(12, 2) (one currency, USD). Times are timestamptz; the sample CSVs are loaded as UTC.
Cross-table rules (for example "order status agrees with its payments") cannot be expressed as
CHECK constraints; they are verified by backend/data/validate_data.py.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import AnalyticsBase

ORDER_STATUSES = ("pending", "processing", "shipped", "delivered", "cancelled")
CHANNELS = ("web", "mobile_app", "marketplace", "call_center")
PAYMENT_METHODS = ("credit_card", "debit_card", "paypal", "bank_transfer", "gift_card")
PAYMENT_STATUSES = ("paid", "failed")
RETURN_REASONS = (
    "defective",
    "wrong_size",
    "not_as_described",
    "changed_mind",
    "damaged_in_transit",
    "arrived_late",
)

Money = Numeric(12, 2)
Timestamp = DateTime(timezone=True)


def one_of(column: str, values: tuple[str, ...], name: str) -> CheckConstraint:
    allowed = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({allowed})", name=name)


def pk() -> Mapped[int]:
    # BY DEFAULT identity: explicit ids from the CSVs are accepted, new rows get the next id.
    return mapped_column(Integer, Identity(always=False), primary_key=True)


def fk(target: str) -> Mapped[int]:
    return mapped_column(Integer, ForeignKey(target), nullable=False)


class Customer(AnalyticsBase):
    __tablename__ = "customers"
    __table_args__ = (Index("ix_customers_created_at", "created_at"),)

    id: Mapped[int] = pk()
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    phone: Mapped[str] = mapped_column(Text, nullable=False)
    country: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)


class Category(AnalyticsBase):
    __tablename__ = "categories"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)


class Supplier(AnalyticsBase):
    __tablename__ = "suppliers"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    country: Mapped[str] = mapped_column(Text, nullable=False)
    contact_email: Mapped[str] = mapped_column(Text, nullable=False)


class Product(AnalyticsBase):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("list_price > 0", name="list_price_positive"),
        CheckConstraint("cost_price > 0 AND cost_price < list_price", name="cost_below_list_price"),
        Index("ix_products_category_id", "category_id"),
        Index("ix_products_supplier_id", "supplier_id"),
    )

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    category_id: Mapped[int] = fk("categories.id")
    supplier_id: Mapped[int] = fk("suppliers.id")
    list_price: Mapped[Decimal] = mapped_column(Money, nullable=False)
    cost_price: Mapped[Decimal] = mapped_column(Money, nullable=False)


class Promotion(AnalyticsBase):
    __tablename__ = "promotions"
    __table_args__ = (
        CheckConstraint("discount_percent BETWEEN 1 AND 100", name="discount_percent_range"),
        CheckConstraint("end_date >= start_date", name="ends_after_start"),
        Index("ix_promotions_start_date_end_date", "start_date", "end_date"),
    )

    id: Mapped[int] = pk()
    code: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    discount_percent: Mapped[int] = mapped_column(Integer, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)


class Order(AnalyticsBase):
    __tablename__ = "orders"
    __table_args__ = (
        one_of("status", ORDER_STATUSES, "status_valid"),
        one_of("channel", CHANNELS, "channel_valid"),
        Index("ix_orders_customer_id", "customer_id"),
        Index("ix_orders_promotion_id", "promotion_id"),
        Index("ix_orders_order_date", "order_date"),
        Index("ix_orders_status_order_date", "status", "order_date"),
    )

    id: Mapped[int] = pk()
    customer_id: Mapped[int] = fk("customers.id")
    promotion_id: Mapped[int | None] = mapped_column(ForeignKey("promotions.id"), nullable=True)
    order_date: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)


class OrderItem(AnalyticsBase):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price > 0", name="unit_price_positive"),
        CheckConstraint("discount >= 0 AND discount <= quantity * unit_price", name="discount_within_line"),
        UniqueConstraint("order_id", "product_id", name="uq_order_items_order_id_product_id"),
        Index("ix_order_items_product_id", "product_id"),
    )

    id: Mapped[int] = pk()
    order_id: Mapped[int] = fk("orders.id")
    product_id: Mapped[int] = fk("products.id")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Money, nullable=False)
    # Amount (not percent) taken off the whole line.
    discount: Mapped[Decimal] = mapped_column(Money, nullable=False)


class Payment(AnalyticsBase):
    __tablename__ = "payments"
    __table_args__ = (
        one_of("method", PAYMENT_METHODS, "method_valid"),
        one_of("status", PAYMENT_STATUSES, "status_valid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        Index("ix_payments_order_id", "order_id"),
        Index("ix_payments_paid_at", "paid_at"),
    )

    id: Mapped[int] = pk()
    order_id: Mapped[int] = fk("orders.id")
    method: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    # Time of the attempt; also set for failed attempts.
    paid_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)


class Shipment(AnalyticsBase):
    __tablename__ = "shipments"
    __table_args__ = (
        CheckConstraint("promised_at > shipped_at", name="promised_after_shipped"),
        CheckConstraint("delivered_at IS NULL OR delivered_at >= shipped_at", name="delivered_after_shipped"),
        Index("ix_shipments_shipped_at", "shipped_at"),
        Index("ix_shipments_delivered_at", "delivered_at"),
    )

    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), nullable=False, unique=True)
    carrier: Mapped[str] = mapped_column(Text, nullable=False)
    promised_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    shipped_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)


class Inventory(AnalyticsBase):
    __tablename__ = "inventory"
    __table_args__ = (
        CheckConstraint("stock_quantity >= 0", name="stock_not_negative"),
        CheckConstraint("reorder_level >= 0", name="reorder_not_negative"),
    )

    id: Mapped[int] = pk()
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, unique=True)
    stock_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    reorder_level: Mapped[int] = mapped_column(Integer, nullable=False)


class Return(AnalyticsBase):
    __tablename__ = "returns"
    __table_args__ = (
        one_of("reason", RETURN_REASONS, "reason_valid"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("refund_amount > 0", name="refund_positive"),
        Index("ix_returns_order_item_id", "order_item_id"),
        Index("ix_returns_returned_at", "returned_at"),
    )

    id: Mapped[int] = pk()
    order_item_id: Mapped[int] = fk("order_items.id")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    refund_amount: Mapped[Decimal] = mapped_column(Money, nullable=False)
    returned_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)


class Review(AnalyticsBase):
    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        UniqueConstraint("customer_id", "product_id", name="uq_reviews_customer_id_product_id"),
        Index("ix_reviews_product_id", "product_id"),
        Index("ix_reviews_created_at", "created_at"),
    )

    id: Mapped[int] = pk()
    customer_id: Mapped[int] = fk("customers.id")
    product_id: Mapped[int] = fk("products.id")
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(Timestamp, nullable=False)
