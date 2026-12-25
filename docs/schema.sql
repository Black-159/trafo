-- trafo schema (PostgreSQL 16+), with comments. Alembic creates the same thing;
-- tests/test_schema.py fails if the two ever differ.
-- Every timestamp is TIMESTAMPTZ. Reports use Europe/Istanbul month boundaries.

CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE districts (
    id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE
);

-- SAIDI/SAIFI denominator: ALL customers the district served that month.
CREATE TABLE district_customer_counts (
    district_id     BIGINT  NOT NULL REFERENCES districts (id),
    month           DATE    NOT NULL,
    customer_count  INTEGER NOT NULL CHECK (customer_count > 0),
    PRIMARY KEY (district_id, month),
    CONSTRAINT month_is_first_day CHECK (EXTRACT(DAY FROM month) = 1)
);

CREATE TABLE transformers (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code             TEXT    NOT NULL UNIQUE,                  -- human-readable: DEMO-0001
    qr_token         UUID    NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    district_id      BIGINT  NOT NULL REFERENCES districts (id),
    rated_power_kva  INTEGER NOT NULL CHECK (rated_power_kva > 0),
    customer_count   INTEGER NOT NULL CHECK (customer_count >= 0),
    installed_on     DATE    NOT NULL,
    is_active        BOOLEAN NOT NULL DEFAULT TRUE,
    -- Solar panels and generators on the customer side. They can feed the transformer
    -- even when its breaker is open.
    generation_kw    INTEGER NOT NULL DEFAULT 0 CHECK (generation_kw >= 0)
);
CREATE INDEX ix_transformers_district ON transformers (district_id);

CREATE TABLE faults (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transformer_id  BIGINT      NOT NULL REFERENCES transformers (id),
    fault_type      TEXT        NOT NULL CHECK (fault_type IN
                      ('overheating', 'oil_leak', 'insulation', 'fuse_blown', 'mechanical', 'other')),
    description     TEXT        NOT NULL DEFAULT '',
    reported_by     TEXT        NOT NULL,
    opened_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at       TIMESTAMPTZ,                               -- NULL = still open
    closed_by       TEXT,
    resolution      TEXT,
    UNIQUE (id, transformer_id),                               -- target of the composite FK in outages
    CONSTRAINT closed_after_opened CHECK (closed_at >= opened_at),
    CONSTRAINT close_fields_together CHECK (
        (closed_at IS NULL AND closed_by IS NULL AND resolution IS NULL) OR
        (closed_at IS NOT NULL AND closed_by IS NOT NULL AND resolution IS NOT NULL))
);
-- One OPEN fault per type and transformer (guards against a double tap on the form).
CREATE UNIQUE INDEX uq_faults_one_open_per_type
    ON faults (transformer_id, fault_type) WHERE closed_at IS NULL;
CREATE INDEX ix_faults_transformer_opened ON faults (transformer_id, opened_at DESC);

-- An outage is not a fault: planned outages have no fault, and power can return
-- before the repair is finished.
CREATE TABLE outages (
    id                  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transformer_id      BIGINT      NOT NULL REFERENCES transformers (id),
    fault_id            BIGINT,
    is_planned          BOOLEAN     NOT NULL,
    started_at          TIMESTAMPTZ NOT NULL,
    restored_at         TIMESTAMPTZ,                           -- NULL = still out
    restored_by         TEXT,                                  -- the SCADA operator
    affected_customers  INTEGER     NOT NULL CHECK (affected_customers > 0),
    isolated_at         TIMESTAMPTZ,                           -- the operator: "switched off and locked"
    isolated_by         TEXT,
    -- An outage cannot point at another transformer's fault.
    FOREIGN KEY (fault_id, transformer_id) REFERENCES faults (id, transformer_id),
    CONSTRAINT restored_after_started CHECK (restored_at > started_at),
    CONSTRAINT restored_by_needs_time CHECK (restored_by IS NULL OR restored_at IS NOT NULL),
    CONSTRAINT planned_has_no_fault CHECK (NOT (is_planned AND fault_id IS NOT NULL)),
    CONSTRAINT isolation_fields_together CHECK ((isolated_at IS NULL) = (isolated_by IS NULL)),
    CONSTRAINT isolated_during_outage CHECK (isolated_at >= started_at AND isolated_at <= restored_at),
    -- Two outages of one transformer cannot overlap in time.
    CONSTRAINT no_overlapping_outages EXCLUDE USING gist (
        transformer_id WITH =, tstzrange(started_at, restored_at) WITH &&)
);
CREATE INDEX ix_outages_started ON outages (started_at);
CREATE INDEX ix_outages_fault ON outages (fault_id);

CREATE TABLE maintenance_logs (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transformer_id  BIGINT      NOT NULL REFERENCES transformers (id),
    kind            TEXT        NOT NULL CHECK (kind IN
                      ('inspection', 'oil_test', 'cleaning', 'part_replacement')),
    notes           TEXT        NOT NULL DEFAULT '',
    performed_by    TEXT        NOT NULL,
    performed_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_maintenance_transformer ON maintenance_logs (transformer_id, performed_at DESC);

-- A person at the transformer. While cleared_at is NULL, the API refuses to record that
-- power was restored. cleared_by is the technician, or the operator who signed them out.
CREATE TABLE site_visits (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    transformer_id  BIGINT      NOT NULL REFERENCES transformers (id),
    technician      TEXT        NOT NULL,
    arrived_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    cleared_at      TIMESTAMPTZ,                               -- NULL = still on site
    cleared_by      TEXT,
    outcome         TEXT        CHECK (outcome IN ('repaired', 'not_repaired', 'unsafe')),
    note            TEXT        NOT NULL DEFAULT '',
    power_off_requested_at  TIMESTAMPTZ,                       -- "please switch it off and lock it"
    earthed_at      TIMESTAMPTZ,                               -- "tested for voltage and earthed"
    CONSTRAINT cleared_after_arrived CHECK (cleared_at >= arrived_at),
    CONSTRAINT requested_after_arrived CHECK (power_off_requested_at >= arrived_at),
    CONSTRAINT earthed_after_arrived CHECK (earthed_at >= arrived_at),
    CONSTRAINT clear_fields_together CHECK (
        (cleared_at IS NULL AND cleared_by IS NULL AND outcome IS NULL) OR
        (cleared_at IS NOT NULL AND cleared_by IS NOT NULL AND outcome IS NOT NULL))
);
CREATE UNIQUE INDEX uq_site_visits_one_open_per_technician
    ON site_visits (transformer_id, lower(technician)) WHERE cleared_at IS NULL;
CREATE INDEX ix_site_visits_transformer ON site_visits (transformer_id, arrived_at DESC);

-- Last SCADA reading per transformer. measured_at decides whether it can still be trusted.
CREATE TABLE scada_states (
    transformer_id     BIGINT PRIMARY KEY REFERENCES transformers (id),
    energized          BOOLEAN     NOT NULL,
    breaker            TEXT        NOT NULL CHECK (breaker IN ('open', 'closed')),
    oil_temperature_c  NUMERIC(5, 1),
    alarm              TEXT        CHECK (alarm IN
                         ('overload', 'high_temperature', 'gas_relay', 'earth_fault')),
    measured_at        TIMESTAMPTZ NOT NULL,
    power_changed_at   TIMESTAMPTZ NOT NULL,                   -- first reading with this value of energized
    CONSTRAINT power_changed_before_reading CHECK (power_changed_at <= measured_at)
);
