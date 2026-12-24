"""Report SQL. Kept as plain SQL so the metric definitions can be read directly.

:start is the first day of the first month, :end the first day of the month AFTER the last one.
Both are dates; AT TIME ZONE turns them into the instant midnight strikes in Istanbul.
"""

from sqlalchemy import text

CUSTOMER_COUNTS = text("""
    SELECT month, customer_count
    FROM district_customer_counts
    WHERE district_id = :district_id AND month >= :start AND month < :end
""")

# One row per is_planned value plus a total row (is_planned IS NULL).
# Only finished interruptions LONGER than three minutes count.
INTERRUPTIONS = text("""
    SELECT o.is_planned,
           count(*)                                                        AS outage_count,
           sum(o.affected_customers)                 AS customer_interruptions,
           sum(extract(epoch FROM o.restored_at - o.started_at) / 60
               * o.affected_customers)                                     AS customer_minutes
    FROM outages o
    JOIN transformers t ON t.id = o.transformer_id
    WHERE t.district_id = :district_id
      AND o.started_at >= CAST(:start AS timestamp) AT TIME ZONE 'Europe/Istanbul'
      AND o.started_at <  CAST(:end   AS timestamp) AT TIME ZONE 'Europe/Istanbul'
      AND o.restored_at - o.started_at > interval '3 minutes'
    GROUP BY GROUPING SETS ((o.is_planned), ())
""")

OPEN_OUTAGES = text("""
    SELECT count(*)
    FROM outages o
    JOIN transformers t ON t.id = o.transformer_id
    WHERE t.district_id = :district_id
      AND o.restored_at IS NULL
      AND o.started_at >= CAST(:start AS timestamp) AT TIME ZONE 'Europe/Istanbul'
      AND o.started_at <  CAST(:end   AS timestamp) AT TIME ZONE 'Europe/Istanbul'
""")

# fault_count: faults OPENED in the period. MTTR: faults CLOSED in the period.
WORST_TRANSFORMERS = text("""
    WITH bounds AS (
        SELECT CAST(:start AS timestamp) AT TIME ZONE 'Europe/Istanbul' AS lo,
               CAST(:end   AS timestamp) AT TIME ZONE 'Europe/Istanbul' AS hi
    )
    SELECT t.id AS transformer_id, t.code, t.district_id,
           count(*) FILTER (WHERE f.opened_at >= b.lo AND f.opened_at < b.hi) AS fault_count,
           round(avg(extract(epoch FROM f.closed_at - f.opened_at) / 3600)
               FILTER (WHERE f.closed_at >= b.lo AND f.closed_at < b.hi), 2) AS mttr_hours
    FROM bounds b
    CROSS JOIN transformers t
    JOIN faults f ON f.transformer_id = t.id
    GROUP BY t.id, b.lo, b.hi
    HAVING count(*) FILTER (WHERE f.opened_at >= b.lo AND f.opened_at < b.hi) > 0
    ORDER BY fault_count DESC, t.id
    LIMIT :limit
""")
