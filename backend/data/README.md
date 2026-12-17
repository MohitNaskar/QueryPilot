# QueryPilot sample company data

Fake e-commerce data used to develop and test QueryPilot's text-to-SQL features. **Everything here is
synthetic**: e-mails end in `@example.com`, phone numbers use the fictional `555-01XX` block and names
come from the Faker library. Nothing is loaded into a database by these scripts; they only write and
check CSV files.

| File | Purpose |
|---|---|
| [generate_data.py](generate_data.py) | Writes one CSV per table into `csv/` (fixed seed, identical output on every run) |
| [validate_data.py](validate_data.py) | Checks the CSVs against the rules below; exits with status 1 on any failure |
| [build_test_questions.py](build_test_questions.py) | Recomputes the expected answers and rewrites [test_questions.md](test_questions.md) and `expected_answers.json` (machine-readable, used by `backend/tests/db`) |
| [common.py](common.py) | Shared seed, dates and column lists |
| `csv/` | Generated CSVs (git-ignored, recreate with `generate_data.py`) |
| [test_questions.md](test_questions.md) | 15 test questions with the SQL idea and expected answer |

## How to run

From the repository root, with the virtual environment active (`source .venv/bin/activate`) and
`pip install -r backend/requirements.txt` done:

```bash
python backend/data/generate_data.py          # writes backend/data/csv/*.csv (about 2 seconds)
python backend/data/validate_data.py          # prints PASS/FAIL per rule, exit code 1 on failure
python backend/data/build_test_questions.py   # optional: refresh test_questions.md
```

The seed is fixed (`SEED` in `common.py`) and Faker is pinned in `requirements.txt`, so the files are
byte-identical on every run. Changing the seed, a weight or the Faker version changes the data and the
expected answers; re-run all three scripts after any change.

## Size

| Table | Rows | Table | Rows |
|---|---:|---|---:|
| customers | 2,000 | payments | 21,183 |
| categories | 10 | shipments | 19,167 |
| suppliers | 40 | inventory | 300 |
| products | 300 | returns | 3,745 |
| promotions | 15 | reviews | 5,025 |
| orders | 20,000 | order_items | 50,382 |

## Relationships

```mermaid
erDiagram
    customers ||--o{ orders : places
    customers ||--o{ reviews : writes
    categories ||--o{ products : groups
    suppliers ||--o{ products : supplies
    promotions |o--o{ orders : "applied to"
    orders ||--|{ order_items : contains
    orders ||--o{ payments : "paid by"
    orders ||--o| shipments : "shipped as"
    products ||--o{ order_items : "sold as"
    products ||--|| inventory : "stocked in"
    products ||--o{ reviews : "reviewed in"
    order_items ||--o{ returns : "returned as"
```

Every table has an integer primary key `id` (1..n). Foreign keys are named `<table>_id`.

## Data dictionary

Money columns are USD with exactly two decimals. Timestamps are `YYYY-MM-DD HH:MM:SS` with no time zone;
dates are `YYYY-MM-DD`. Empty CSV cells are NULL.

### customers
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| full_name | text | Fake full name. **Personal data in a real system.** |
| email | text | Unique, always `...@example.com`. **Personal data in a real system.** |
| phone | text | Fictional `+1-AAA-555-01XX`. **Personal data in a real system.** |
| country | text | Country of the customer (12 countries, US is about 40%) |
| created_at | timestamp | Sign-up time; never after the customer's first order |

### categories
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| name | text | Unique. Electronics, Home & Kitchen, Clothing, Shoes, Beauty, Sports & Outdoors, Books, Toys & Games, Garden, Office Supplies |

### suppliers
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| name | text | Unique fictional company name |
| country | text | Where the supplier is based |
| contact_email | text | `...@example.com` |

### products
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| name | text | Unique product name (30 per category) |
| category_id | integer | FK to `categories.id` |
| supplier_id | integer | FK to `suppliers.id` |
| list_price | decimal(10,2) | Current selling price (from 1 Jan 2026) |
| cost_price | decimal(10,2) | Cost to the company; always below `list_price` |

### promotions
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| code | text | Unique promotion code, e.g. `BLACKFRIDAY26` |
| discount_percent | integer | Percentage off each line (10-25) |
| start_date | date | First valid day |
| end_date | date | Last valid day; may be in the future |

### orders
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key; ids follow `order_date` |
| customer_id | integer | FK to `customers.id` |
| promotion_id | integer, optional | FK to `promotions.id`; empty when no promotion was used |
| order_date | timestamp | When the order was placed |
| status | text | `pending`, `processing`, `shipped`, `delivered` or `cancelled` (see below) |
| channel | text | `web`, `mobile_app`, `marketplace` or `call_center` |

There is no order total column. The total is the sum of its lines: `quantity x unit_price - discount`.

### order_items
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| order_id | integer | FK to `orders.id` |
| product_id | integer | FK to `products.id` |
| quantity | integer | Units bought (1-5) |
| unit_price | decimal(10,2) | Price per unit at the time of purchase (up to about 8% below today's `list_price` for products that had a price rise on 1 Jan 2026) |
| discount | decimal(10,2) | **Amount** (not percent) taken off the whole line; `0.00` unless the order used a promotion |

### payments
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| order_id | integer | FK to `orders.id` |
| method | text | `credit_card`, `debit_card`, `paypal`, `bank_transfer` or `gift_card` |
| status | text | `paid` or `failed` |
| amount | decimal(10,2) | The order total that was attempted or collected |
| paid_at | timestamp | Time of the attempt (for failed attempts too) |

An order has at most one `paid` payment, and may have one or two `failed` attempts before it.

### shipments
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| order_id | integer | FK to `orders.id`; only orders that were dispatched have a shipment |
| carrier | text | `SwiftShip`, `NorthStar Freight`, `BlueLine Express` or `GreenPost` |
| promised_at | timestamp | Promised delivery time (may be in the future for parcels still on their way) |
| shipped_at | timestamp | Dispatch time |
| delivered_at | timestamp, optional | Empty while still in transit |

### inventory
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key (equals `product_id`) |
| product_id | integer | FK to `products.id`; one row per product |
| stock_quantity | integer | Units on hand at 17 Dec 2026 |
| reorder_level | integer | Re-order when `stock_quantity` falls below this |

### returns
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| order_item_id | integer | FK to `order_items.id`; the line must belong to a delivered order |
| quantity | integer | Units returned (at most the quantity bought) |
| reason | text | `defective`, `wrong_size`, `not_as_described`, `changed_mind`, `damaged_in_transit` or `arrived_late` |
| refund_amount | decimal(10,2) | Money refunded; never above what was paid for those units |
| returned_at | timestamp | After delivery |

### reviews
| Column | Type | Description |
|---|---|---|
| id | integer | Primary key |
| customer_id | integer | FK to `customers.id`; the customer received this product |
| product_id | integer | FK to `products.id` |
| rating | integer | 1-5 |
| comment | text | Short template comment |
| created_at | timestamp | After the customer received the product |

## Business definitions

- **Reporting period:** 1 Jan 2025 to 17 Dec 2026. Nothing is dated later, except promised delivery
  times and promotion end dates.
- **Last quarter** = Jul-Sep 2026 (Q3), compared with Apr-Jun 2026 (Q2). Oct-Dec 2026 is a partial
  quarter and is not used in the test questions.
- **Completed order** = `orders.status = 'delivered'`.
- **Net revenue** = `quantity x unit_price - discount - refunds`, for completed orders, dated by
  `order_date` (a refund reduces the revenue of the order it came from, not of the month of the return).
- **Average order value** = sum of `quantity x unit_price - discount` over completed orders / number
  of completed orders (before refunds).
- **Gross margin** = `(line value - quantity x cost_price) / line value` (before refunds).
- **Return rate** = units returned / units sold, completed orders.
- **Late delivery** = `delivered_at > promised_at`.
- **Best sellers** = products ranked by units sold in the period (completed orders).

### Order status

| Status | Payments | Shipment |
|---|---|---|
| `pending` | no successful payment (nothing yet, failed attempts, or a bank transfer still settling) | none |
| `processing` | one successful payment | none yet |
| `shipped` | one successful payment | dispatched, `delivered_at` empty |
| `delivered` | one successful payment equal to the order total | dispatched and delivered |
| `cancelled` | no successful payment (none, or only failed attempts) | none |

## What the data is designed to contain

These patterns make the data interesting to question:

- **Seasonality:** Nov-Dec volume is far above the rest of the year, with spikes on Black Friday and
  Cyber Monday; Toys peak in Dec, Garden in spring, Office Supplies in Aug-Sep, Sports in summer.
- **Growing categories:** Electronics, Beauty, Sports & Outdoors. **Declining:** Books, Office
  Supplies, Garden (year over year).
- **Late deliveries:** about 16% overall, roughly double in the holiday peak, and worst for
  `SwiftShip`. Late parcels are returned more often and rated lower.
- **Returns:** much higher for Shoes and Clothing; one supplier's products are returned about twice
  as often as the rest.
- **Payments:** about 6% of orders have a failed payment followed by a successful one; some cancelled
  orders have only failed payments.
- **Stock:** several of the top-selling products are below their reorder level.

## Validation rules

`validate_data.py` checks 64 rules in eight groups. It reads only the CSV files.

1. **Files and ids:** exact column names, unique integer ids (1..n), planned row counts.
2. **Foreign keys:** every `*_id` points to an existing row (only `orders.promotion_id` may be empty).
3. **Values:** e-mails at `example.com`, fictional phone block, unique names and codes, money with two
   decimals, `cost_price < unit_price <= list_price`, valid enumerations, ratings and stock levels.
4. **Dates:** all inside 1 Jan 2025 - 17 Dec 2026 (none in the future), customers sign up before
   ordering, orders fall inside promotion windows, payment, dispatch, delivery, return and review
   happen in a logical order.
5. **Status consistency:** each order status agrees with its payments and shipment, payments equal the
   order total, and discounts equal the promotion percentage.
6. **Returns and reviews:** returns only for delivered items, never above the quantity bought or the
   amount paid (per item and per order); reviews only from customers who received the product.
7. **Net revenue:** line revenue equals the collected payments for every delivered order, and no order
   has negative net revenue. Quarterly totals are printed.
8. **Realism:** seasonal peak, growing and declining categories, one clear fastest-growing category
   in Q2 to Q3 2026, late-delivery rate and holiday effect, higher returns in Shoes and Clothing,
   failed-then-successful payments, low-stock best sellers, and no ties that would make a test answer
   ambiguous.

## Notes and limitations

- All money uses `Decimal`; there is a single currency and no tax or shipping charges.
- `payments.paid_at` is the time of the attempt, including failed ones.
- The generator itself is not a security boundary or a model of a real company; the numbers are
  plausible, not real.
- `csv/` is git-ignored. Loading the files into PostgreSQL is done by `python -m app.database.loader` (see [docs/database.md](../../docs/database.md)).
