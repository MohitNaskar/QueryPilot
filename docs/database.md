# Database layer

QueryPilot uses one PostgreSQL 16 server (Docker Compose) with two databases:

| Database | Purpose | State |
|---|---|---|
| `shop_analytics` | The company data that questions are asked about (12 tables) | Schema managed by Alembic, loaded from the sample CSVs |
| `querypilot` | QueryPilot's own data: accounts, refresh tokens and the account audit log (query history comes later) | Managed by its own Alembic environment (`app_alembic.ini`), see [development.md](development.md#authentication-backend) |

This document covers the database layer only. There is no authentication, SQL validation, agent or API
code yet.

## Roles and the security model

| Role | Created by | Can do | Used for |
|---|---|---|---|
| `querypilot_admin` | Docker Compose (`POSTGRES_USER`) | Superuser | Only `python -m app.database.provision`. The application never connects as this role. |
| `querypilot_owner` | provisioning script | Owns both databases and their objects; no superuser, no CREATEDB, no CREATEROLE | Alembic migrations and the data loader. Owns the app database tables and is the account the API uses for them. Never used for generated SQL. |
| `querypilot_reader` | provisioning script | `LOGIN` only. `CONNECT` to `shop_analytics`, `USAGE` on schema `public`, `SELECT` on the 12 company tables | Running validated, generated SQL (a later step). |

`querypilot_reader` is not a superuser, has no CREATEDB / CREATEROLE / REPLICATION / BYPASSRLS, has no role
memberships (so it inherits nothing such as `pg_read_all_data`), and is limited to 20 connections.
It has **no** privilege on `alembic_version`, on sequences, or on `querypilot`.

The provisioning script also:

- revokes `PUBLIC` privileges (`CONNECT`, `TEMPORARY`, `CREATE`) on both databases, so only named roles can
  connect and nobody can create temporary tables in `shop_analytics`;
- revokes `CREATE` on schema `public` from `PUBLIC` in both databases;
- sets `statement_timeout = 10s` and `default_transaction_read_only = on` on the reader role, and
  `timezone = UTC` on `shop_analytics` (so a date such as `'2026-07-01'` always means midnight UTC).

### Grants are the real boundary

A role can change its own session settings (`SET statement_timeout = 0`,
`SET default_transaction_read_only = off`, `BEGIN READ WRITE`). The role defaults are therefore only a safety
net. What actually stops writes and DDL is that the reader holds no `INSERT/UPDATE/DELETE/TRUNCATE`
privilege and cannot create objects; the tests prove the refusals still happen after switching the session to
read-write.

**Requirements for later steps:**

1. The backend must set `statement_timeout` and `default_transaction_read_only` **on every query/connection
   itself**, not rely on the role defaults. `get_analytics_reader_engine()` in
   [connection.py](../backend/app/database/connection.py) already passes both as connection options.
2. **Step 3 (SQL validation) must reject `SET`, `RESET`, `BEGIN`/`START TRANSACTION ... READ WRITE`,
   `SET SESSION CHARACTERISTICS` and any other non-`SELECT` statement.** Without that, generated SQL could
   remove the timeout (a denial-of-service risk). It still could not write, because of the grants.
3. Use only the reader engine for generated SQL. Never hand the owner or admin credentials to anything that
   executes model-generated text.

## Configuration

All connection settings are loaded by [config.py](../backend/app/core/config.py) (Pydantic Settings) from
environment variables or a `.env` file at the repository root or in `backend/`. Passwords are `SecretStr`
values: they are never printed in a settings repr, and connection URLs are built at runtime, so no password is
stored in code, in `docker-compose.yml` or in `alembic.ini`.

Create `.env` (it is git-ignored) with the variables below. Use a different strong password for each of the
three accounts, for example `python -c "import secrets; print(secrets.token_urlsafe(24))"`:

```dotenv
# Application
APP_NAME=QueryPilot
APP_ENV=development
DEBUG=true
GOOGLE_API_KEY=
SECRET_KEY=<generate; 32+ characters, signs access tokens>

# First administrator (read only by `python -m app.auth.seed`; remove the password afterwards)
SEED_ADMIN_NAME=
SEED_ADMIN_EMAIL=
SEED_ADMIN_PASSWORD=
FRONTEND_URL=http://localhost:5173

# PostgreSQL server (docker-compose.yml and the provisioning script)
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_USER=querypilot_admin
POSTGRES_PASSWORD=<generate>

# Owner and read-only roles (created by the provisioning script)
ANALYTICS_OWNER_USER=querypilot_owner
ANALYTICS_OWNER_PASSWORD=<generate>
ANALYTICS_READER_USER=querypilot_reader
ANALYTICS_READER_PASSWORD=<generate>

# Optional overrides
# ANALYTICS_DB_NAME=shop_analytics
# APP_DB_NAME=querypilot
# ANALYTICS_STATEMENT_TIMEOUT_MS=10000
# DATABASE_URL=   # application database; use the owner role's credentials when it is first used
```

If another PostgreSQL already listens on port 5432 on your machine, set `POSTGRES_PORT` to a free port
(for example `55432`). The container's port is bound to `127.0.0.1` only.

## Commands (fresh clone to green tests)

Run from the repository root unless stated. The virtual environment must be active
(`source .venv/bin/activate`) with `pip install -r backend/requirements.txt` done.

```bash
# 1. Start PostgreSQL and wait until it is healthy
docker compose up -d
docker compose ps                         # STATUS should read "healthy"

# 2. Sample data (skip if backend/data/csv/ already exists)
python backend/data/generate_data.py
python backend/data/validate_data.py      # must pass before loading

# 3. Roles, databases and privileges (safe to repeat, also on an existing volume)
cd backend
python -m app.database.provision

# 4. Create the schema in shop_analytics
alembic upgrade head

# 5. Load the CSVs (one transaction, safe to repeat)
python -m app.database.loader

# 6. Tests (need the running database)
pytest
```

`pytest` alone also works on a fresh database: its session fixture provisions, migrates and loads first. If
PostgreSQL is not reachable the database tests are **skipped**; set `REQUIRE_DB_TESTS=1` to make that a
failure (for CI).

Stop and start the database:

```bash
docker compose stop        # keep the data
docker compose start
docker compose down        # remove the container, keep the volume
docker compose down -v     # also delete the data volume (everything is lost)
```

## Schema

Twelve typed SQLAlchemy 2.x models live in [analytics.py](../backend/app/models/analytics.py), using the
`psycopg` driver. Migrations are in [migrations/](../backend/migrations) and target `shop_analytics` only.

```bash
alembic upgrade head       # create everything (also grants SELECT to the reader)
alembic downgrade base     # drop all 12 tables
alembic check              # fails if the models and the migration have drifted apart
alembic revision --autogenerate -m "describe the change"
```

- **Keys:** integer `id` primary keys (`GENERATED BY DEFAULT AS IDENTITY`, so the CSV ids are accepted and new
  rows continue after them). Every `<name>_id` is a foreign key. `orders.promotion_id` is optional.
- **Types:** `NUMERIC(12, 2)` for money, `timestamptz` for times (the CSV times carry no zone and are loaded as
  UTC), `date` for promotion dates, `text` for strings.
- **Unique:** `customers.email`, `categories.name`, `suppliers.name`, `products.name`, `promotions.code`,
  `shipments.order_id`, `inventory.product_id`, `(order_items.order_id, product_id)`,
  `(reviews.customer_id, product_id)`.
- **Checks:** allowed values for order status/channel, payment method/status and return reason; positive
  prices, quantities, amounts and refunds; `cost_price < list_price`; `discount` between 0 and the line value;
  rating 1-5; discount percent 1-100; promotion end not before start; `promised_at > shipped_at`;
  `delivered_at >= shipped_at`; stock and reorder level not negative.
- **Indexes:** every foreign key, plus `customers.created_at`, `orders.order_date`,
  `(orders.status, order_date)`, `payments.paid_at`, `shipments.shipped_at` / `delivered_at`,
  `returns.returned_at`, `reviews.created_at` and the promotion date range.

Rules that span tables (for example "an order's status agrees with its payments and shipment", "returns never
exceed what was paid") cannot be CHECK constraints and are still verified by
[validate_data.py](../backend/data/validate_data.py).

## Loading data

[loader.py](../backend/app/database/loader.py) reads the CSVs in dependency order and writes them in **one
transaction** as the owner role.

- **Idempotent:** rows are upserted by `id`, and unchanged rows are not rewritten, so a second run changes
  nothing. Afterwards each table must hold exactly the rows of its CSV; extra rows in the database are
  reported as an error instead of being kept silently.
- **Atomic:** the CSVs are parsed before the database is touched, and any database error rolls everything back.
- **Sequences:** every id sequence is reset to the highest loaded id.
- **Reset:** `python -m app.database.loader --reset --confirm shop_analytics` empties the 12 tables first
  (`TRUNCATE ... RESTART IDENTITY`). It refuses unless `APP_ENV=development`, the server host is
  `localhost`/`127.0.0.1`/`::1`, and the database name is typed as `--confirm`.

## Tests

`backend/tests/db/` runs against real PostgreSQL:

| File | Covers |
|---|---|
| `test_reader_permissions.py` | SELECT on all 12 tables; no INSERT, UPDATE, DELETE, TRUNCATE, DROP, ALTER, CREATE (including temporary tables, schemas, views, functions), also after switching the session to read-write; no access to `alembic_version` or `querypilot`; role attributes; no `PUBLIC` privileges; a 30 s `pg_sleep` is cancelled by the 10 s timeout |
| `test_loading.py` | Row counts equal the CSVs; loading twice changes nothing (rows, content, row versions); a failed load rolls back; malformed CSVs are rejected; sequences reset; reset guards |
| `test_reference_queries.py` | Each of the 15 SQL ideas in `backend/data/test_questions.md` runs as the reader and returns the expected answer |
| `test_migrations.py` | Upgrade, downgrade and upgrade on a scratch database; models match the migration; the migration grants the reader SELECT; provisioning is repeatable |

## Open points

- The reader can still connect to the `postgres` maintenance database and `template1` (PostgreSQL grants
  `CONNECT` on them to `PUBLIC`). It has no useful privileges there, but production should also restrict
  `pg_hba.conf` so the reader may only connect to `shop_analytics`.
- Anyone who can read `pg_catalog` can see the table and column names of the whole database. That is expected
  for schema introspection; it exposes names only, not data.
- `docker compose` needs `POSTGRES_PASSWORD` in `.env` (or the shell environment); it refuses to start
  without it.
- The `.env.example` files could not be created in this environment (blocked by the organisation's content
  policy). Until they are added, use the variable list above.
