"""Initial schema. docs/schema.sql documents the result of all migrations; a test compares them."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

STATEMENTS = (
    """
    CREATE EXTENSION IF NOT EXISTS btree_gist
    """,
    """
    CREATE TABLE districts (
        id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        name  TEXT NOT NULL UNIQUE
    )
    """,
    """
    CREATE TABLE district_customer_counts (
        district_id     BIGINT  NOT NULL REFERENCES districts (id),
        month           DATE    NOT NULL,
        customer_count  INTEGER NOT NULL CHECK (customer_count > 0),
        PRIMARY KEY (district_id, month),
        CONSTRAINT month_is_first_day CHECK (EXTRACT(DAY FROM month) = 1)
    )
    """,
    """
    CREATE TABLE transformers (
        id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        code             TEXT    NOT NULL UNIQUE,
        qr_token         UUID    NOT NULL UNIQUE DEFAULT gen_random_uuid(),
        district_id      BIGINT  NOT NULL REFERENCES districts (id),
        rated_power_kva  INTEGER NOT NULL CHECK (rated_power_kva > 0),
        customer_count   INTEGER NOT NULL CHECK (customer_count >= 0),
        installed_on     DATE    NOT NULL,
        is_active        BOOLEAN NOT NULL DEFAULT TRUE
    )
    """,
    """
    CREATE INDEX ix_transformers_district ON transformers (district_id)
    """,
    """
    CREATE TABLE faults (
        id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        transformer_id  BIGINT      NOT NULL REFERENCES transformers (id),
        fault_type      TEXT        NOT NULL CHECK (fault_type IN
                          ('overheating', 'oil_leak', 'insulation', 'fuse_blown', 'mechanical', 'other')),
        description     TEXT        NOT NULL DEFAULT '',
        reported_by     TEXT        NOT NULL,
        opened_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
        closed_at       TIMESTAMPTZ,
        closed_by       TEXT,
        resolution      TEXT,
        UNIQUE (id, transformer_id),
        CONSTRAINT closed_after_opened CHECK (closed_at >= opened_at),
        CONSTRAINT close_fields_together CHECK (
            (closed_at IS NULL AND closed_by IS NULL AND resolution IS NULL) OR
            (closed_at IS NOT NULL AND closed_by IS NOT NULL AND resolution IS NOT NULL))
    )
    """,
    """
    CREATE UNIQUE INDEX uq_faults_one_open_per_type
        ON faults (transformer_id, fault_type) WHERE closed_at IS NULL
    """,
    """
    CREATE INDEX ix_faults_transformer_opened ON faults (transformer_id, opened_at DESC)
    """,
    """
    CREATE TABLE outages (
        id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        transformer_id      BIGINT      NOT NULL REFERENCES transformers (id),
        fault_id            BIGINT,
        is_planned          BOOLEAN     NOT NULL,
        started_at          TIMESTAMPTZ NOT NULL,
        restored_at         TIMESTAMPTZ,
        affected_customers  INTEGER     NOT NULL CHECK (affected_customers > 0),
    
        FOREIGN KEY (fault_id, transformer_id) REFERENCES faults (id, transformer_id),
        CONSTRAINT restored_after_started CHECK (restored_at > started_at),
        CONSTRAINT planned_has_no_fault CHECK (NOT (is_planned AND fault_id IS NOT NULL)),
    
        CONSTRAINT no_overlapping_outages EXCLUDE USING gist (
            transformer_id WITH =, tstzrange(started_at, restored_at) WITH &&)
    )
    """,
    """
    CREATE INDEX ix_outages_started ON outages (started_at)
    """,
    """
    CREATE INDEX ix_outages_fault ON outages (fault_id)
    """,
    """
    CREATE TABLE maintenance_logs (
        id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        transformer_id  BIGINT      NOT NULL REFERENCES transformers (id),
        kind            TEXT        NOT NULL CHECK (kind IN
                          ('inspection', 'oil_test', 'cleaning', 'part_replacement')),
        notes           TEXT        NOT NULL DEFAULT '',
        performed_by    TEXT        NOT NULL,
        performed_at    TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX ix_maintenance_transformer ON maintenance_logs (transformer_id, performed_at DESC)
    """,
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute(
        "DROP TABLE maintenance_logs, outages, faults, transformers, "
        "district_customer_counts, districts"
    )
