"""The database itself must refuse bad data, whatever the application does."""

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from app.core.db import get_engine
from tests.conftest import ROOT, TEST_URL

OUTAGE = (
    "INSERT INTO outages (transformer_id, fault_id, is_planned, started_at, restored_at, "
    "affected_customers) VALUES "
)


@pytest.mark.parametrize(
    ("constraint", "sql"),
    [
        (
            "uq_faults_one_open_per_type",
            "INSERT INTO faults (transformer_id, fault_type, reported_by) "
            "VALUES (1, 'oil_leak', 'x')",
        ),
        ("close_fields_together", "UPDATE faults SET closed_at = now() WHERE id = 2"),
        (
            "closed_after_opened",
            "UPDATE faults SET closed_at = '2020-01-01', closed_by = 'x', resolution = 'x' "
            "WHERE id = 2",
        ),
        ("planned_has_no_fault", OUTAGE + "(1, 1, TRUE, '2027-01-01', NULL, 5)"),
        ("outages_fault_id_transformer_id_fkey", OUTAGE + "(3, 1, FALSE, '2027-01-01', NULL, 5)"),
        (
            "no_overlapping_outages",
            OUTAGE + "(1, NULL, FALSE, '2026-03-05 10:30+03', '2026-03-05 12:00+03', 5)",
        ),
        ("month_is_first_day", "INSERT INTO district_customer_counts VALUES (1, '2026-04-02', 5)"),
        ("restored_after_started", OUTAGE + "(3, NULL, FALSE, '2027-01-02', '2027-01-02', 5)"),
        ("isolation_fields_together", "UPDATE outages SET isolated_at = started_at"),
        (
            "isolated_during_outage",
            "UPDATE outages SET isolated_by = 'x', isolated_at = started_at - interval '1 minute'",
        ),
        (
            "isolated_during_outage",
            "UPDATE outages SET isolated_by = 'x', isolated_at = restored_at + interval '1 minute' "
            "WHERE restored_at IS NOT NULL",
        ),
        (
            "earthed_after_arrived",
            "INSERT INTO site_visits (transformer_id, technician, arrived_at, earthed_at) "
            "VALUES (1, 'x', '2026-03-05 10:00+03', '2026-03-05 09:00+03')",
        ),
    ],
)
def test_bad_rows_are_rejected(metrics_fixture, constraint, sql):
    with pytest.raises(IntegrityError) as caught, get_engine().begin() as connection:
        connection.execute(text(sql))
    assert caught.value.orig.diag.constraint_name == constraint


def _describe(connection: psycopg.Connection) -> list[tuple]:
    return connection.execute("""
        SELECT 'column', c.table_name, c.column_name, c.data_type, c.is_nullable,
               coalesce(c.column_default, ''), c.is_identity
        FROM information_schema.columns c
        WHERE c.table_schema = 'public' AND c.table_name <> 'alembic_version'
        UNION ALL
        SELECT 'constraint', conrelid::regclass::text, conname, pg_get_constraintdef(oid),
               '', '', ''
        FROM pg_constraint
        WHERE connamespace = 'public'::regnamespace
          AND conrelid <> coalesce(to_regclass('alembic_version'), 0)
        UNION ALL
        SELECT 'index', tablename, indexname, indexdef, '', '', ''
        FROM pg_indexes WHERE schemaname = 'public' AND tablename <> 'alembic_version'
        ORDER BY 1, 2, 3
    """).fetchall()


def test_migration_matches_documented_schema():
    test_dsn = make_url(TEST_URL).set(drivername="postgresql")
    scratch = test_dsn.set(database="trafo_schema_test")
    admin = psycopg.connect(test_dsn.render_as_string(hide_password=False), autocommit=True)
    admin.execute("DROP DATABASE IF EXISTS trafo_schema_test")
    admin.execute("CREATE DATABASE trafo_schema_test")
    try:
        with psycopg.connect(scratch.render_as_string(hide_password=False)) as documented:
            documented.execute((ROOT / "docs/schema.sql").read_text(encoding="utf-8"))
            expected = _describe(documented)
        assert _describe(admin) == expected
        assert len(expected) > 40
    finally:
        admin.execute("DROP DATABASE trafo_schema_test")
        admin.close()


def test_models_match_migration():
    command.check(Config(ROOT / "alembic.ini"))
