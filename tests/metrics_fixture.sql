-- Hand-calculated check data for an empty schema.
-- Period: 2026-03 (Europe/Istanbul). Only outages LONGER than 3 minutes count.
--
-- Expected for district Alfa, 10,000 customers served:
--   counted outages: 60 min x 500, 120 min x 1000, 30 min x 2000
--   SAIDI = (30,000 + 120,000 + 60,000) / 10,000 = 21.0 min
--   SAIFI = (500 + 1000 + 2000) / 10,000         = 0.35
--   CAIDI = 21.0 / 0.35                          = 60.0 min
--   open_outages = 1
-- Unplanned part: SAIDI = 15.0, SAIFI = 0.15
-- Planned part:   SAIDI =  6.0, SAIFI = 0.20
-- DEMO-0001:      2 faults, 1 closed, MTTR = 3.0 hours
--
-- Must NOT count: the 3-minute interruption, the ongoing outage, the one that starts in
-- March by UTC but in April by Istanbul time, and the one in district Beta.

INSERT INTO districts (name) VALUES ('Alfa'), ('Beta');
INSERT INTO district_customer_counts VALUES (1, '2026-03-01', 10000), (2, '2026-03-01', 5000);

INSERT INTO transformers (code, district_id, rated_power_kva, customer_count, installed_on) VALUES
    ('DEMO-0001', 1, 1000, 2000, '2010-01-01'),
    ('DEMO-0002', 1, 1000, 2000, '2018-01-01'),
    ('DEMO-0003', 2,  400,  800, '2015-01-01');

INSERT INTO faults (transformer_id, fault_type, reported_by, opened_at, closed_at, closed_by, resolution) VALUES
    (1, 'fuse_blown', 'tech-1', '2026-03-05 10:00+03', '2026-03-05 13:00+03', 'tech-1', 'fuse replaced'),
    (1, 'oil_leak',   'tech-2', '2026-03-10 08:00+03', NULL, NULL, NULL);

INSERT INTO outages (transformer_id, fault_id, is_planned, started_at, restored_at, affected_customers) VALUES
    (1, 1,    FALSE, '2026-03-05 10:00+03', '2026-03-05 11:00+03',  500),  -- 60 min
    (1, 2,    FALSE, '2026-03-10 08:00+03', '2026-03-10 10:00+03', 1000),  -- 120 min
    (2, NULL, TRUE,  '2026-03-15 09:00+03', '2026-03-15 09:30+03', 2000),  -- 30 min, planned
    (2, NULL, FALSE, '2026-03-20 09:00+03', '2026-03-20 09:03+03', 2000),  -- exactly 3 min: too short
    (2, NULL, FALSE, '2026-03-25 09:00+03', NULL,                  2000),  -- ongoing
    (1, NULL, FALSE, '2026-03-31 22:30+00', '2026-03-31 23:30+00', 2000),  -- 1 April 01:30 in Istanbul
    (3, NULL, FALSE, '2026-03-12 09:00+03', '2026-03-12 10:00+03',  800);  -- district Beta
