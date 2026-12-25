"""The start of a job: request, isolation, earthing. And since when SCADA has seen no power."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

STATEMENTS = (
    """
    ALTER TABLE transformers
        ADD COLUMN generation_kw INTEGER NOT NULL DEFAULT 0 CHECK (generation_kw >= 0)
    """,
    """
    ALTER TABLE outages
        ADD COLUMN isolated_at TIMESTAMPTZ,
        ADD COLUMN isolated_by TEXT,
        ADD CONSTRAINT isolation_fields_together CHECK ((isolated_at IS NULL) = (isolated_by IS NULL)),
        ADD CONSTRAINT isolated_during_outage CHECK (isolated_at >= started_at AND isolated_at <= restored_at)
    """,
    """
    ALTER TABLE site_visits
        ADD COLUMN power_off_requested_at TIMESTAMPTZ,
        ADD COLUMN earthed_at TIMESTAMPTZ,
        ADD CONSTRAINT requested_after_arrived CHECK (power_off_requested_at >= arrived_at),
        ADD CONSTRAINT earthed_after_arrived CHECK (earthed_at >= arrived_at)
    """,
    "ALTER TABLE scada_states ADD COLUMN power_changed_at TIMESTAMPTZ",
    # Nothing better is known about old rows than the time of their last reading.
    "UPDATE scada_states SET power_changed_at = measured_at",
    """
    ALTER TABLE scada_states
        ALTER COLUMN power_changed_at SET NOT NULL,
        ADD CONSTRAINT power_changed_before_reading CHECK (power_changed_at <= measured_at)
    """,
)


def upgrade() -> None:
    for statement in STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("ALTER TABLE scada_states DROP COLUMN power_changed_at")
    op.execute("ALTER TABLE site_visits DROP COLUMN earthed_at, DROP COLUMN power_off_requested_at")
    op.execute("ALTER TABLE outages DROP COLUMN isolated_by, DROP COLUMN isolated_at")
    op.execute("ALTER TABLE transformers DROP COLUMN generation_kw")
