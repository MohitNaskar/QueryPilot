-- ─────────────────────────────────────────────────────────────────────────────
-- QueryPilot — Neon database provisioning
-- Run this in the Neon SQL Editor (or via psql) using the default neondb_owner
-- role BEFORE running Alembic migrations or loading data.
--
-- This creates two databases, two application roles, and the correct grants.
-- Run once per Neon project.
-- ─────────────────────────────────────────────────────────────────────────────

-- ── 1. Create databases ───────────────────────────────────────────────────────
-- Neon: databases are created per-branch. If your Neon project already has a
-- default "neondb" database, rename it or create two new ones via the Neon
-- console (Branch → Databases → Add database).
-- Then run the rest of this script.

-- ── 2. Create roles ───────────────────────────────────────────────────────────
-- Run this in the querypilot database connection.

-- Owner role: runs migrations and data loading. Can CREATE/ALTER tables.
CREATE ROLE querypilot_owner WITH LOGIN PASSWORD 'CHANGE_ME_OWNER';

-- Reader role: runs validated, generated SQL. SELECT-only on analytics tables.
CREATE ROLE querypilot_reader WITH LOGIN PASSWORD 'CHANGE_ME_READER';

-- ── 3. Grant app DB ownership ──────────────────────────────────────────────────
-- Connect to the querypilot database and run:
GRANT ALL ON DATABASE querypilot TO querypilot_owner;
ALTER DATABASE querypilot OWNER TO querypilot_owner;

-- ── 4. Grant analytics DB ownership ───────────────────────────────────────────
-- Connect to the shop_analytics database and run:
GRANT ALL ON DATABASE shop_analytics TO querypilot_owner;
ALTER DATABASE shop_analytics OWNER TO querypilot_owner;

-- ── 5. Grant reader SELECT on analytics tables ─────────────────────────────────
-- After running migrations (alembic upgrade head), connect to shop_analytics as
-- querypilot_owner and run:

GRANT USAGE ON SCHEMA public TO querypilot_reader;

GRANT SELECT ON
    customers,
    categories,
    suppliers,
    products,
    promotions,
    orders,
    order_items,
    payments,
    shipments,
    inventory,
    returns,
    reviews
TO querypilot_reader;

-- Ensure the reader gets SELECT on future tables too.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT ON TABLES TO querypilot_reader;

-- ── 6. Restrict reader: no access to the querypilot app DB ────────────────────
-- Neon: by default a role can connect to all databases it has CONNECT on.
-- Revoke the reader from the app DB so it can never read users/tokens/audit logs.
REVOKE CONNECT ON DATABASE querypilot FROM querypilot_reader;
