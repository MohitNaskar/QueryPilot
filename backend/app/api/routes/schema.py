"""GET /schema — structured metadata about the shop_analytics database.

Built entirely from Python model metadata and policy data; no database query needed.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.dependencies import require_role
from app.database.base import AnalyticsBase
from app.models import analytics as _  # ensure all models are imported and registered  # noqa: F401
from app.security.policy import SENSITIVE_BY_TABLE, TABLE_ROW_ESTIMATES

router = APIRouter(prefix="/schema", tags=["schema"])

_TABLE_DESCRIPTIONS: dict[str, str] = {
    "customers": "People who have placed at least one order.",
    "categories": "Product categories.",
    "suppliers": "Product suppliers and their contact details.",
    "products": "Items available for sale, with pricing and category.",
    "promotions": "Discount codes and their active date ranges.",
    "orders": "Purchase orders placed by customers.",
    "order_items": "Individual line items within an order.",
    "payments": "Payment transactions for orders.",
    "shipments": "Fulfilment and delivery tracking per order.",
    "inventory": "Current stock levels and reorder thresholds per product.",
    "returns": "Returned items and refund amounts.",
    "reviews": "Customer ratings and free-text comments on products.",
}

_SENSITIVE_LABELS: dict[tuple[str, str], str] = {
    ("customers", "full_name"): "Personal name",
    ("customers", "email"): "Email address",
    ("customers", "phone"): "Phone number",
    ("suppliers", "contact_email"): "Contact email",
    ("products", "cost_price"): "Internal cost data",
}

_TYPE_MAP: dict[str, str] = {
    "TEXT": "text",
    "INTEGER": "integer",
    "NUMERIC": "numeric",
    "DATETIME": "timestamp",
    "DATE": "date",
}


def _sql_type(col) -> str:
    name = type(col.type).__name__.upper()
    return _TYPE_MAP.get(name, name.lower())


class SchemaColumn(BaseModel):
    name: str
    type: str
    nullable: bool
    primaryKey: bool
    references: dict | None = None
    sensitive: str | None = None


class SchemaTable(BaseModel):
    name: str
    description: str
    rowEstimate: int
    columns: list[SchemaColumn]


class SchemaRelationship(BaseModel):
    from_: dict
    to: dict
    kind: str

    model_config = {"populate_by_name": True}


class SchemaMetadata(BaseModel):
    database: str
    tables: list[SchemaTable]
    relationships: list[dict]


def _build_schema() -> SchemaMetadata:
    metadata = AnalyticsBase.metadata
    tables: list[SchemaTable] = []
    relationships: list[dict] = []

    for table_name, table in sorted(metadata.tables.items()):
        cols: list[SchemaColumn] = []
        for col in table.columns:
            refs = None
            if col.foreign_keys:
                fk = next(iter(col.foreign_keys))
                target_parts = fk.target_fullname.split(".")
                refs = {"table": target_parts[0], "column": target_parts[1]}
                # Only add each FK relationship once (from the child column side)
                relationships.append({
                    "from": {"table": table_name, "column": col.name},
                    "to": {"table": target_parts[0], "column": target_parts[1]},
                    "kind": "many-to-one",
                })
            sensitive = _SENSITIVE_LABELS.get((table_name, col.name))
            cols.append(SchemaColumn(
                name=col.name,
                type=_sql_type(col),
                nullable=col.nullable if col.nullable is not None else True,
                primaryKey=col.primary_key,
                references=refs,
                sensitive=sensitive,
            ))
        tables.append(SchemaTable(
            name=table_name,
            description=_TABLE_DESCRIPTIONS.get(table_name, ""),
            rowEstimate=TABLE_ROW_ESTIMATES.get(table_name, 1_000),
            columns=cols,
        ))

    return SchemaMetadata(database="shop_analytics", tables=tables, relationships=relationships)


# Cache the schema (it never changes at runtime)
_SCHEMA: SchemaMetadata | None = None


@router.get("", response_model=SchemaMetadata)
def get_schema(_user=Depends(require_role("analyst", "reviewer"))):
    """The shop_analytics schema: tables, columns (with sensitive flags) and relationships."""
    global _SCHEMA
    if _SCHEMA is None:
        _SCHEMA = _build_schema()
    return _SCHEMA
