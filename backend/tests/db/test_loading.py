"""Loading the CSVs: counts, idempotency, atomicity, sequences and the reset guard."""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pytest
import sqlalchemy as sa

from app.core.config import Settings
from app.database.base import AnalyticsBase
from app.database.connection import get_analytics_owner_engine
from app.database.loader import LoadError, load

TABLES = [table.name for table in AnalyticsBase.metadata.sorted_tables]


def snapshot(connection: sa.Connection) -> dict[str, tuple]:
    """Row count, content hash and the newest row version (xmin) for every table."""
    result = {}
    for name in TABLES:
        result[name] = connection.execute(
            sa.text(
                f'SELECT count(*), md5(string_agg(t::text, \',\' ORDER BY t.id)), max(t.xmin::text::bigint) FROM "{name}" t'
            )
        ).one()
    return {name: tuple(row) for name, row in result.items()}


def csv_count(csv_dir: Path, name: str) -> int:
    with (csv_dir / f"{name}.csv").open(newline="", encoding="utf-8") as handle:
        return sum(1 for _ in csv.DictReader(handle))


def test_row_counts_match_the_csvs(analytics_ready, csv_dir) -> None:
    with get_analytics_owner_engine().connect() as connection:
        for name in TABLES:
            stored = connection.execute(sa.text(f'SELECT count(*) FROM "{name}"')).scalar_one()
            assert stored == csv_count(csv_dir, name), name


def test_loading_twice_changes_nothing(analytics_ready, csv_dir) -> None:
    engine = get_analytics_owner_engine()
    with engine.connect() as connection:
        before = snapshot(connection)
    counts = load(engine, csv_dir)
    with engine.connect() as connection:
        after = snapshot(connection)
    assert after == before  # same rows, same content, and unchanged rows were not even rewritten
    assert counts == {name: csv_count(csv_dir, name) for name in TABLES}


def test_failed_load_leaves_the_database_unchanged(analytics_ready, csv_dir, tmp_path) -> None:
    broken = tmp_path / "csv"
    shutil.copytree(csv_dir, broken)
    # An early table changes (would be visible if the load were not atomic) ...
    rows = list(csv.reader((broken / "categories.csv").open(encoding="utf-8")))
    rows[1][1] = "Renamed by a failed load"
    csv.writer((broken / "categories.csv").open("w", newline="", encoding="utf-8"), lineterminator="\n").writerows(rows)
    # ... and a late table has a broken foreign key, so the load fails at the end.
    rows = list(csv.reader((broken / "reviews.csv").open(encoding="utf-8")))
    rows[1][rows[0].index("product_id")] = "999999"
    csv.writer((broken / "reviews.csv").open("w", newline="", encoding="utf-8"), lineterminator="\n").writerows(rows)

    engine = get_analytics_owner_engine()
    with engine.connect() as connection:
        before = snapshot(connection)
    with pytest.raises(sa.exc.IntegrityError):
        load(engine, broken)
    with engine.connect() as connection:
        assert snapshot(connection) == before


def test_malformed_csv_is_rejected_before_touching_the_database(analytics_ready, csv_dir, tmp_path) -> None:
    broken = tmp_path / "csv"
    shutil.copytree(csv_dir, broken)
    text = (broken / "orders.csv").read_text(encoding="utf-8").replace("customer_id", "client_id", 1)
    (broken / "orders.csv").write_text(text, encoding="utf-8")
    engine = get_analytics_owner_engine()
    with engine.connect() as connection:
        before = snapshot(connection)
    with pytest.raises(LoadError, match="do not match"):
        load(engine, broken)
    with engine.connect() as connection:
        assert snapshot(connection) == before


def test_extra_rows_in_the_database_are_reported_not_silently_kept(analytics_ready, csv_dir) -> None:
    engine = get_analytics_owner_engine()
    with engine.connect() as connection:
        connection.execute(sa.text("INSERT INTO categories (name) VALUES ('Extra row')"))  # not committed
        connection.commit()
    try:
        with pytest.raises(LoadError, match="11 rows but the CSV has 10"):
            load(engine, csv_dir)
    finally:
        with engine.begin() as connection:
            connection.execute(sa.text("DELETE FROM categories WHERE name = 'Extra row'"))
    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT count(*) FROM categories")).scalar_one() == 10


def test_id_sequences_are_reset_to_the_highest_id(analytics_ready, csv_dir) -> None:
    engine = get_analytics_owner_engine()
    with engine.begin() as connection:
        # Use up some ids so a missing reset would show (sequences never roll back).
        connection.execute(sa.text("SELECT nextval(pg_get_serial_sequence('public.categories', 'id'))"))
        connection.execute(sa.text("SELECT nextval(pg_get_serial_sequence('public.orders', 'id'))"))
    load(engine, csv_dir)
    with engine.connect() as connection:
        for name in TABLES:
            highest = connection.execute(sa.text(f'SELECT max(id) FROM "{name}"')).scalar_one()
            last = connection.execute(
                sa.text("SELECT last_value FROM pg_sequences WHERE sequencename = :seq"),
                {"seq": f"{name}_id_seq"},
            ).scalar_one()
            assert last == highest, name


def test_reset_refuses_outside_development(analytics_ready, csv_dir) -> None:
    engine = get_analytics_owner_engine()
    production = analytics_ready.model_copy(update={"app_env": "production"})
    with engine.connect() as connection:
        before = snapshot(connection)
    with pytest.raises(LoadError, match="not 'development'"):
        load(engine, csv_dir, reset=True, settings=production, confirm=production.analytics_db_name)
    with engine.connect() as connection:
        assert snapshot(connection) == before


def test_reset_needs_the_database_name_as_confirmation(analytics_ready, csv_dir) -> None:
    engine = get_analytics_owner_engine()
    development = analytics_ready.model_copy(update={"app_env": "development"})
    for confirm in (None, "yes", "querypilot"):
        with pytest.raises(LoadError, match="Confirm by passing"):
            load(engine, csv_dir, reset=True, settings=development, confirm=confirm)


def test_reset_refuses_a_remote_server(analytics_ready, csv_dir) -> None:
    remote = analytics_ready.model_copy(update={"app_env": "development", "postgres_host": "db.example.com"})
    with pytest.raises(LoadError, match="not local"):
        load(get_analytics_owner_engine(), csv_dir, reset=True, settings=remote, confirm=remote.analytics_db_name)


def test_confirmed_reset_in_development_reloads_identical_data(analytics_ready: Settings, csv_dir) -> None:
    if analytics_ready.app_env != "development":
        pytest.skip("reset only runs in development")
    engine = get_analytics_owner_engine()
    with engine.connect() as connection:
        before = snapshot(connection)
    load(engine, csv_dir, reset=True, settings=analytics_ready, confirm=analytics_ready.analytics_db_name)
    with engine.connect() as connection:
        after = snapshot(connection)
    assert [v[:2] for v in after.values()] == [v[:2] for v in before.values()]  # same counts and content
