-- WP-P3-06 extension / Phase 3 altitude-band reporting views (P3-G3 extension)
-- Idempotent CREATE OR REPLACE VIEW statements. Read-only with respect to base
-- tables: no INSERT/UPDATE/DELETE/DDL beyond replacing these three views.
-- Business questions and grains are documented at each view.
-- Sources: project_dw dimensions and facts only. No synthetic rows, no
-- extrapolation, no band spine; absent band-cell rows mean missing coverage,
-- never zero activity (D3-009).
-- The altitude band is a reporting-layer derivation from the measured
-- altitude_msl_ft column. It is not a physical 3D grid cell and does not change
-- dim_spatial_grid or any Phase 2 fact grain (D3-021).
-- Reproduce with the stored queries under Phase3/sql/analytical/ and re-run the
-- Phase 3 altitude-view evidence workflow.
-- Check linkage: DQ3-A-001 (row/measure reconciliation), DQ3-A-002 (query
-- traceability), DQ3-A-003 (coverage labels), DQ3-A-007 (altitude-band
-- assignment and dwell reconciliation).


-- 01. Observed altitude-band crowding by UTC hour, site, and 2D grid cell.
-- Business question (Q1): how crowded do different altitude layers and map grids
--   become throughout a typical day and night in the observed airport area?
-- Grain: one row per UTC date x UTC hour x site x source system x 2D grid cell x
--   altitude band that has tracking observations. An absent row is missing
--   coverage, never "zero traffic".
-- Coverage: hour_utc, day_of_week_name, and day_part_utc are UTC-clock labels,
--   not local solar time. The altitude band is derived from altitude_msl_ft; rows
--   with no measured altitude are kept under UNKNOWN and are not low altitude.
-- Reproduce: this view definition and Phase3/scripts/verify_altitude_views.py
--   (DQ3-A-007).
CREATE OR REPLACE VIEW project_reporting.vw_altitude_band_hourly AS
WITH banded AS (
    SELECT
        f.event_ts,
        (f.event_ts AT TIME ZONE 'UTC')::date AS date_utc,
        EXTRACT(HOUR FROM f.event_ts AT TIME ZONE 'UTC')::smallint AS hour_utc,
        EXTRACT(ISODOW FROM f.event_ts AT TIME ZONE 'UTC')::smallint AS day_of_week_iso,
        TRIM(TO_CHAR(f.event_ts AT TIME ZONE 'UTC', 'FMDay')) AS day_of_week_name,
        (
            EXTRACT(ISODOW FROM f.event_ts AT TIME ZONE 'UTC') IN (6, 7)
        ) AS is_weekend_utc,
        CASE
            WHEN EXTRACT(HOUR FROM f.event_ts AT TIME ZONE 'UTC') BETWEEN 6 AND 17
                THEN 'DAY_UTC_CLOCK'
            ELSE 'NIGHT_UTC_CLOCK'
        END AS day_part_utc,
        f.site_key,
        f.source_system,
        f.grid_key,
        f.vehicle_key,
        f.altitude_msl_ft,
        f.ground_speed_kts,
        CASE
            WHEN f.altitude_msl_ft IS NULL THEN 8
            WHEN f.altitude_msl_ft < 0 THEN 0
            WHEN f.altitude_msl_ft < 3000 THEN 1
            WHEN f.altitude_msl_ft < 6000 THEN 2
            WHEN f.altitude_msl_ft < 10000 THEN 3
            WHEN f.altitude_msl_ft < 18000 THEN 4
            WHEN f.altitude_msl_ft < 25000 THEN 5
            WHEN f.altitude_msl_ft < 35000 THEN 6
            ELSE 7
        END AS altitude_band_order
    FROM project_dw.fact_vehicle_tracking f
    WHERE f.site_key > 0
      AND f.vehicle_key > 0
      AND f.grid_key > 0
),
band_defs AS (
    SELECT
        d.altitude_band_order,
        d.altitude_band_name,
        d.altitude_min_ft,
        d.altitude_max_ft
    FROM (
        VALUES
            (0, 'BELOW 0 ft MSL', NULL::numeric, 0::numeric),
            (1, '0-2999 ft MSL', 0::numeric, 3000::numeric),
            (2, '3000-5999 ft MSL', 3000::numeric, 6000::numeric),
            (3, '6000-9999 ft MSL', 6000::numeric, 10000::numeric),
            (4, '10000-17999 ft MSL', 10000::numeric, 18000::numeric),
            (5, '18000-24999 ft MSL', 18000::numeric, 25000::numeric),
            (6, '25000-34999 ft MSL', 25000::numeric, 35000::numeric),
            (7, '35000+ ft MSL', 35000::numeric, NULL::numeric),
            (8, 'UNKNOWN', NULL::numeric, NULL::numeric)
    ) AS d(altitude_band_order, altitude_band_name, altitude_min_ft, altitude_max_ft)
),
aggregated AS (
    SELECT
        b.date_utc,
        b.hour_utc,
        b.day_of_week_iso,
        b.day_of_week_name,
        b.is_weekend_utc,
        b.day_part_utc,
        b.site_key,
        b.source_system,
        b.grid_key,
        b.altitude_band_order,
        COUNT(*)::bigint AS tracking_positions,
        COUNT(DISTINCT b.vehicle_key)::bigint AS distinct_vehicles,
        ROUND(AVG(b.altitude_msl_ft), 2) AS avg_altitude_msl_ft,
        MIN(b.altitude_msl_ft) AS min_altitude_msl_ft,
        MAX(b.altitude_msl_ft) AS max_altitude_msl_ft,
        ROUND(AVG(b.ground_speed_kts), 2) AS avg_ground_speed_kts,
        MAX(b.ground_speed_kts) AS max_ground_speed_kts,
        COUNT(*) FILTER (WHERE b.altitude_msl_ft IS NULL)::bigint AS positions_missing_altitude,
        COUNT(*) FILTER (WHERE b.ground_speed_kts IS NULL)::bigint AS positions_missing_speed,
        MIN(b.event_ts) AS first_event_ts,
        MAX(b.event_ts) AS last_event_ts
    FROM banded b
    GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
)
SELECT
    a.date_utc,
    a.hour_utc,
    a.day_of_week_iso,
    a.day_of_week_name,
    a.is_weekend_utc,
    a.day_part_utc,
    a.site_key,
    s.site_code,
    s.site_name,
    a.source_system,
    a.grid_key,
    g.grid_cell_id,
    g.lat_bin,
    g.lon_bin,
    d.altitude_band_order,
    d.altitude_band_name,
    d.altitude_min_ft,
    d.altitude_max_ft,
    a.tracking_positions,
    a.distinct_vehicles,
    a.avg_altitude_msl_ft,
    a.min_altitude_msl_ft,
    a.max_altitude_msl_ft,
    a.avg_ground_speed_kts,
    a.max_ground_speed_kts,
    a.positions_missing_altitude,
    a.positions_missing_speed,
    a.first_event_ts,
    a.last_event_ts,
    CASE
        WHEN a.positions_missing_altitude = a.tracking_positions
            THEN 'UNKNOWN_ALTITUDE - not low altitude and not a measured layer'
        ELSE 'OBSERVED'
    END AS altitude_coverage_status,
    'OBSERVED'::text AS coverage_status
FROM aggregated a
JOIN project_dw.dim_site s ON s.site_key = a.site_key
JOIN project_dw.dim_spatial_grid g ON g.grid_key = a.grid_key
JOIN band_defs d ON d.altitude_band_order = a.altitude_band_order
WHERE a.tracking_positions > 0;


-- 02. Observed altitude-band occupancy by site and 2D grid cell.
-- Business question (Q2): which parts of the observed sky stay occupied the
--   longest and therefore need the most careful capacity management?
-- Grain: one row per site x source system x 2D grid cell x altitude band that has
--   tracking observations.
-- Occupancy method: the same conservative rule as the Phase 2 occupancy fact. For
--   each vehicle, adjacent samples in the same UTC hour, grid cell, and altitude
--   band contribute at most 60 seconds. Isolated samples and gaps over 60 seconds
--   contribute zero. This is a lower-bound observation estimate, not total
--   exposure. It is a reporting-layer unit, not a new persisted fact.
-- Coverage: observed_hours counts distinct UTC hour buckets with observations.
--   An absent band-cell row is missing coverage, never zero occupancy (D3-009).
-- Reproduce: this view definition and Phase3/scripts/verify_altitude_views.py
--   (DQ3-A-007).
CREATE OR REPLACE VIEW project_reporting.vw_altitude_band_grid AS
WITH banded AS (
    SELECT
        f.tracking_id,
        f.event_ts,
        f.time_key,
        f.site_key,
        f.source_system,
        f.grid_key,
        f.vehicle_key,
        f.altitude_msl_ft,
        f.ground_speed_kts,
        CASE
            WHEN f.altitude_msl_ft IS NULL THEN 8
            WHEN f.altitude_msl_ft < 0 THEN 0
            WHEN f.altitude_msl_ft < 3000 THEN 1
            WHEN f.altitude_msl_ft < 6000 THEN 2
            WHEN f.altitude_msl_ft < 10000 THEN 3
            WHEN f.altitude_msl_ft < 18000 THEN 4
            WHEN f.altitude_msl_ft < 25000 THEN 5
            WHEN f.altitude_msl_ft < 35000 THEN 6
            ELSE 7
        END AS altitude_band_order
    FROM project_dw.fact_vehicle_tracking f
    WHERE f.site_key > 0
      AND f.vehicle_key > 0
      AND f.grid_key > 0
),
gapped AS (
    SELECT
        b.tracking_id,
        b.event_ts,
        b.time_key,
        b.site_key,
        b.source_system,
        b.grid_key,
        b.vehicle_key,
        b.altitude_msl_ft,
        b.ground_speed_kts,
        b.altitude_band_order,
        b.event_ts - LAG(b.event_ts) OVER (
            PARTITION BY
                b.vehicle_key,
                b.time_key,
                b.grid_key,
                b.altitude_band_order
            ORDER BY b.event_ts, b.tracking_id
        ) AS observation_gap
    FROM banded b
),
dwell AS (
    SELECT
        g.site_key,
        g.source_system,
        g.grid_key,
        g.altitude_band_order,
        SUM(
            CASE
                WHEN g.observation_gap IS NOT NULL
                 AND g.observation_gap > INTERVAL '0 seconds'
                 AND g.observation_gap <= INTERVAL '60 seconds'
                    THEN EXTRACT(EPOCH FROM g.observation_gap)
                ELSE 0
            END
        ) AS observed_seconds
    FROM gapped g
    GROUP BY 1, 2, 3, 4
),
band_defs AS (
    SELECT
        d.altitude_band_order,
        d.altitude_band_name,
        d.altitude_min_ft,
        d.altitude_max_ft
    FROM (
        VALUES
            (0, 'BELOW 0 ft MSL', NULL::numeric, 0::numeric),
            (1, '0-2999 ft MSL', 0::numeric, 3000::numeric),
            (2, '3000-5999 ft MSL', 3000::numeric, 6000::numeric),
            (3, '6000-9999 ft MSL', 6000::numeric, 10000::numeric),
            (4, '10000-17999 ft MSL', 10000::numeric, 18000::numeric),
            (5, '18000-24999 ft MSL', 18000::numeric, 25000::numeric),
            (6, '25000-34999 ft MSL', 25000::numeric, 35000::numeric),
            (7, '35000+ ft MSL', 35000::numeric, NULL::numeric),
            (8, 'UNKNOWN', NULL::numeric, NULL::numeric)
    ) AS d(altitude_band_order, altitude_band_name, altitude_min_ft, altitude_max_ft)
),
aggregated AS (
    SELECT
        b.site_key,
        b.source_system,
        b.grid_key,
        b.altitude_band_order,
        COUNT(*)::bigint AS tracking_positions,
        COUNT(DISTINCT b.vehicle_key)::bigint AS distinct_vehicles,
        COUNT(DISTINCT date_trunc('hour', b.event_ts AT TIME ZONE 'UTC'))::bigint AS observed_hours,
        COUNT(DISTINCT (b.event_ts AT TIME ZONE 'UTC')::date)::bigint AS observed_dates,
        MIN(b.event_ts) AS first_event_ts,
        MAX(b.event_ts) AS last_event_ts,
        ROUND(AVG(b.altitude_msl_ft), 2) AS avg_altitude_msl_ft,
        MIN(b.altitude_msl_ft) AS min_altitude_msl_ft,
        MAX(b.altitude_msl_ft) AS max_altitude_msl_ft,
        ROUND(AVG(b.ground_speed_kts), 2) AS avg_ground_speed_kts,
        MAX(b.ground_speed_kts) AS max_ground_speed_kts,
        COUNT(*) FILTER (WHERE b.altitude_msl_ft IS NULL)::bigint AS positions_missing_altitude,
        COUNT(*) FILTER (WHERE b.ground_speed_kts IS NULL)::bigint AS positions_missing_speed
    FROM banded b
    GROUP BY 1, 2, 3, 4
)
SELECT
    a.site_key,
    s.site_code,
    s.site_name,
    a.source_system,
    a.grid_key,
    g.grid_cell_id,
    g.lat_bin,
    g.lon_bin,
    d.altitude_band_order,
    d.altitude_band_name,
    d.altitude_min_ft,
    d.altitude_max_ft,
    a.tracking_positions,
    a.distinct_vehicles,
    a.observed_hours,
    a.observed_hours AS observed_cell_hours,
    a.observed_dates,
    a.first_event_ts,
    a.last_event_ts,
    a.avg_altitude_msl_ft,
    a.min_altitude_msl_ft,
    a.max_altitude_msl_ft,
    a.avg_ground_speed_kts,
    a.max_ground_speed_kts,
    a.positions_missing_altitude,
    a.positions_missing_speed,
    COALESCE(w.observed_seconds, 0)::numeric AS observed_seconds,
    ROUND(COALESCE(w.observed_seconds, 0) / 60.0, 2) AS observed_occupancy_minutes,
    ROW_NUMBER() OVER (
        PARTITION BY a.site_key
        ORDER BY a.tracking_positions DESC, a.observed_hours DESC,
                 d.altitude_band_order, g.grid_cell_id
    )::bigint AS traffic_rank_within_site,
    NTILE(4) OVER (
        PARTITION BY a.site_key
        ORDER BY a.tracking_positions ASC, a.observed_hours ASC,
                 d.altitude_band_order, g.grid_cell_id
    )::bigint AS low_traffic_quartile_within_site,
    CASE
        WHEN a.positions_missing_altitude = a.tracking_positions
            THEN 'UNKNOWN_ALTITUDE - not low altitude and not a measured layer'
        WHEN COALESCE(w.observed_seconds, 0) > 0
            THEN 'OBSERVED_DWELL'
        ELSE 'OBSERVED_NO_ADJACENT_SAMPLE_WITHIN_60_SEC'
    END AS occupancy_evidence_status,
    CASE
        WHEN a.positions_missing_altitude = 0 THEN 'ALL_POSITIONS_HAVE_ALTITUDE'
        WHEN a.positions_missing_altitude < a.tracking_positions THEN 'PARTIAL_ALTITUDE_COVERAGE'
        ELSE 'NO_ALTITUDE_VALUES'
    END AS altitude_measure_status,
    'OBSERVED'::text AS coverage_status
FROM aggregated a
JOIN project_dw.dim_site s ON s.site_key = a.site_key
JOIN project_dw.dim_spatial_grid g ON g.grid_key = a.grid_key
JOIN band_defs d ON d.altitude_band_order = a.altitude_band_order
LEFT JOIN dwell w
       ON w.site_key = a.site_key
      AND w.source_system = a.source_system
      AND w.grid_key = a.grid_key
      AND w.altitude_band_order = a.altitude_band_order
WHERE a.tracking_positions > 0;


-- 03. Observed low-traffic altitude-band candidates for corridor screening.
-- Business question (Q10): which altitude bands and geographic zones show both
--   low observed traffic and few recorded close encounters, making them
--   candidates for further study?
-- Grain: one row per site x source system x 2D grid cell x altitude band that has
--   at least one observed UTC hour.
-- Encounter evidence: fact_close_encounter rows are recorded per 2D cell, not per
--   altitude band. cell_detected_encounters is therefore repeated across the
--   bands of a cell and is explicitly labeled as cell-level, not altitude-
--   attributed. Zero means no encounter facts were recorded, never proof of no
--   encounters. This view is screening only; it is not a connected route, an
--   approval, or a safety clearance (L-007).
-- Reproduce: this view definition and Phase3/scripts/verify_altitude_views.py
--   (DQ3-A-007).
CREATE OR REPLACE VIEW project_reporting.vw_altitude_band_candidates AS
WITH cell_encounters AS (
    SELECT
        e.site_key,
        e.grid_key,
        COUNT(*)::bigint AS cell_detected_encounters
    FROM project_dw.fact_close_encounter e
    WHERE e.site_key > 0
      AND e.grid_key > 0
    GROUP BY 1, 2
)
SELECT
    ROW_NUMBER() OVER (
        PARTITION BY b.site_key
        ORDER BY b.low_traffic_quartile_within_site ASC,
                 b.tracking_positions ASC,
                 b.observed_hours DESC,
                 b.altitude_band_order,
                 b.grid_cell_id
    )::bigint AS screening_rank_within_site,
    b.site_key,
    b.site_code,
    b.source_system,
    b.grid_key,
    b.grid_cell_id,
    b.lat_bin,
    b.lon_bin,
    b.altitude_band_order,
    b.altitude_band_name,
    b.altitude_min_ft,
    b.altitude_max_ft,
    b.tracking_positions,
    b.distinct_vehicles,
    b.observed_hours,
    b.observed_cell_hours,
    b.observed_seconds,
    b.observed_occupancy_minutes,
    b.positions_missing_altitude,
    b.altitude_measure_status,
    b.traffic_rank_within_site,
    b.low_traffic_quartile_within_site,
    COALESCE(e.cell_detected_encounters, 0)::bigint AS cell_detected_encounters,
    CASE
        WHEN COALESCE(e.cell_detected_encounters, 0) = 0
            THEN 'NO_ENCOUNTER_FACTS_RECORDED - not proof of no encounters'
        ELSE 'ENCOUNTER_FACTS_RECORDED_IN_2D_CELL'
    END AS encounter_evidence_status,
    'ENCOUNTERS_ARE_2D_CELL_LEVEL - not altitude-attributed'::text
        AS encounter_attribution,
    'SCREENING_ONLY - observed band-cell, not an approved corridor'::text
        AS screening_status
FROM project_reporting.vw_altitude_band_grid b
LEFT JOIN cell_encounters e
       ON e.site_key = b.site_key
      AND e.grid_key = b.grid_key
WHERE b.observed_hours >= 1;
