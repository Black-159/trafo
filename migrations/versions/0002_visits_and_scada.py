"""Site visits, the last SCADA reading, and who restored the power."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

STATEMENTS = (
    """
    ALTER TABLE outages
        ADD COLUMN restored_by TEXT,
        ADD CONSTRAINT restored_by_needs_time CHECK (restored_by IS NULL OR restored_at IS NOT NULL)
    """,
    """
    CREATE TABLE site_visits (
        id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        transformer_id  BIGINT      NOT NULL REFERENCES transformers (id),
        technician      TEXT        NOT NULL,
        arrived_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
        cleared_at      TIMESTAMPTZ,
        cleared_by      TEXT,
        outcome         TEXT        CHECK (outcome IN ('repaired', 'not_repaired', 'unsafe')),
        note            TEXT        NOT NULL DEFAULT '',
        CONSTRAINT cleared_after_arrived CHECK (cleared_at >= arrived_at),
        CONSTRAINT clear_fields_together CHECK (
            (cleared_at IS NULL AND cleared_by IS NULL AND outcome IS NULL) OR
            (cleared_at IS NOT NULL AND cleared_by IS NOT NULL AND outcome IS NOT NULL))
    )
    """,
    """
    CREATE UNIQUE INDEX uq_site_visits_one_open_per_technician
        ON site_visits (transformer_id, lower(technician)) WHERE cleared_at IS NULL
    """,
    """
    CREATE INDEX ix_site_visits_transformer ON site_visits (transformer_id, arrived_at DESC)
    """,
    """
    CREATE TABLE scada_states (
        transformer_id     BIGINT PRIMARY KEY REFERENCES transformers (id),
        energized          BOOLEAN     NOT NULL,
        breaker            TEXT        NOT NULL CHECK (breaker IN ('open', 'closed')),
        oil_temperature_c  NUMERIC(5, 1),
        alarm              TEXT        CHECK (alarm IN
                             ('overload', 'high_temperature', 'gas_relay', 'earth_fault')),
        measured_at        TIMESTAMPTZ NOT NULL
    )
    """,
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE scada_states, site_visits")
    op.execute("ALTER TABLE outages DROP COLUMN restored_by")
