# Phase 3 gold views (WP-P3-04 / P3-G3) and altitude-band views (WP-P3-06 extension)

`Phase3/sql/views/01_gold_views.sql` creates the three read-only reporting views
for the Power BI layer. `Phase3/sql/views/02_altitude_band_views.sql` creates the
three read-only altitude-band views added by decision `D3-021`. Both files are
idempotent and do not write, drop, or replace any Phase 2 base table.

## Views

| View | Grain | Business question | Query linkage |
| --- | --- | --- | --- |
| `project_reporting.vw_monthly_traffic_growth` | One row per real site per UTC calendar month with tracking observations | How does observed traffic change month over month at each site? | `Phase3/sql/analytical/01_monthly_traffic_growth.sql` (`QW-P3-02-01`) |
| `project_reporting.vw_vehicle_analysis` | One row per real `dim_vehicle` member (`vehicle_key > 0`) | How active is each observed vehicle, where, and at which UTC hour is its activity highest? | `Phase3/sql/analytical/04_vehicle_activity_summary.sql` (`QW-P3-02-04`) and the hour aggregation in `QW-P3-02-06` |
| `project_reporting.vw_source_performance` | One row per source system present in `dim_vehicle` | How much observed traffic and journey activity comes from each source, and what is its observed coverage? | `Phase3/sql/analytical/05_source_performance.sql` (`QW-P3-02-05`) |
| `project_reporting.vw_altitude_band_hourly` | UTC date × hour × site × source × 2D grid cell × altitude band | Q1: how crowded are altitude layers and grid cells through the UTC day/night clock? | `Phase3/sql/views/02_altitude_band_views.sql` (view 01); `DQ3-A-007` |
| `project_reporting.vw_altitude_band_grid` | Site × source × 2D grid cell × altitude band | Q2: which observed band-cells stay occupied longest, using the 60-second dwell cap? | `Phase3/sql/views/02_altitude_band_views.sql` (view 02); `DQ3-A-007` |
| `project_reporting.vw_altitude_band_candidates` | Site × source × 2D grid cell × altitude band with ≥1 observed hour | Q10: which band-cells screen as low-observed-traffic candidates for further study? | `Phase3/sql/views/02_altitude_band_views.sql` (view 03); `DQ3-A-007` |

All views list columns explicitly. No `SELECT *` is used.

## Coverage and grain rules

- Rows are observed facts only. There is no month spine, interpolation, or
  extrapolation.
- Absent rows mean missing coverage, never zero activity (`D3-009`).
- `vw_vehicle_analysis` and `vw_source_performance` keep zero-fact members and
  label them with `NO_TRACKING_COVERAGE` / `NO_JOURNEY_COVERAGE` text. The labels
  are not numeric zeros and must not be presented as zero activity.
- `vw_monthly_traffic_growth` includes only site-months with tracking facts, so a
  missing site-month is a coverage gap. Month-over-month growth is `NULL` when
  there is no prior observed month, when the prior observed month is not adjacent,
  or when the prior month has zero positions. The status column records why.
- `vw_vehicle_analysis` is source-scoped identity, not an operator identity
  (`L3-003`). Its time-of-day fields are a summary of observed hours, not a
  complete 24-hour profile.
- `vw_source_performance` uses the documented mapping: `TARTAN` = `MANNED_ADSB`;
  `NIGHTJAR`, `NOMINAL_DJI`, and `DJI` = `UAS`; anything else = `OTHER`.
  UAS sources staged in `dim_vehicle` without loaded facts appear with zero facts
  and coverage labels, not as proof of zero UAS activity (`L-008`).
- `vw_source_performance` reports the observed month count, first/last observed
  month and their position counts, and the peak observed month. It does not invent
  a new source growth percentage KPI.

### Altitude-band rules (`D3-021`)

- The altitude band is derived in the reporting view from the measured
  `fact_vehicle_tracking.altitude_msl_ft`. It is **not** a physical 3D grid, does
  not change `dim_spatial_grid`, and does not change any Phase 2 fact grain.
- Bands are fixed and documented: `BELOW 0`, `0-2999`, `3000-5999`, `6000-9999`,
  `10000-17999`, `18000-24999`, `25000-34999`, `35000+` (all ft MSL), and
  `UNKNOWN`. A missing altitude is `UNKNOWN` and must never be described as low
  altitude.
- `day_of_week_name`, `is_weekend_utc`, `day_part_utc`, and `hour_utc` are
  UTC-clock labels. They are not local solar time; the dashboard must say so.
- `vw_altitude_band_grid.observed_occupancy_minutes` applies the Phase 2
  conservative rule: adjacent samples for the same vehicle, UTC hour, grid cell,
  and band contribute at most 60 seconds. It is a lower-bound observation
  estimate, not total exposure, and is a reporting-layer metric rather than a new
  persisted fact.
- `vw_altitude_band_candidates` is screening only (`L-007`). Encounters are
  recorded per 2D cell, not per altitude band, so the candidate view repeats the
  cell encounter count across bands and labels it as not altitude-attributed. Zero
  means no encounter facts were recorded, never proof of no encounters.
- Absent band-cell rows mean missing coverage, never zero traffic (`D3-009`).

## Apply and verification

No local database is used. The approved paths are the protected workflows
`.github/workflows/wp-p3-gold-views.yml` (gold views) and
`.github/workflows/wp-p3-altitude-views.yml` (altitude-band views):

1. `verify`: opens a writer transaction, runs the DDL, reconciles rows and
   measures, checks the `aerogrid_reader` grant, and **rolls back**. No view is
   persisted.
2. `apply`: runs the same checks, commits, then opens a separate
   `aerogrid_reader` connection in `READ ONLY` mode and selects every view.

The apply runs require the `warehouse` environment, the writer secret
`DATABASE_URL`, the reader secret `READONLY_DATABASE_URL`, a `main` ref, the
`WAREHOUSE_CI_APPROVED` environment variable, and the run-time confirmation
`APPROVE_WP3_GOLD_VIEWS` or `APPROVE_WP3_ALTITUDE_VIEWS`. The workflows may run
`verify` on a work-package branch, but they refuse `apply` there.

Local dry runs are allowed only with a temporary writer URL supplied through the
environment; the default is rollback-only:

```powershell
python Phase3/scripts/verify_gold_views.py
python Phase3/scripts/verify_altitude_views.py
```

Never place a connection string in a file, command history, or chat. The scripts
redact DSN-like text from their output and evidence.

## Evidence and checks

- Evidence: `Phase3/evidence/gold_views_<UTC>.md`, written by
  `Phase3/scripts/verify_gold_views.py`, and
  `Phase3/evidence/altitude_views_<UTC>.md`, written by
  `Phase3/scripts/verify_altitude_views.py`.
- `DQ3-A-001`: each gold view row count equals the documented fact/dimension
  grain; the sum of `tracking_positions` and `journeys_observed` equals the fact
  totals; the key count equals the row count.
- `DQ3-A-003`: zero-fact members carry coverage labels.
- `DQ3-A-007`: each altitude view row count equals its documented band grain; the
  sum of `tracking_positions` and `positions_missing_altitude` equals the fact
  totals; the dwell seconds equal the independently recomputed 60-second-capped
  dwell; the band order is within 0-8; the key count equals the row count.
- Static tests: `python -m pytest -q Phase3/tests` checks the view counts, names,
  grain comments, coverage labels, `LAG`/dwell rules, and the no-write/no-`SELECT *`
  guards.
- `pglast` parsing is run when the package is available in the environment.

## Reversibility

The views are read-only projections. The workflow does not drop or alter them.
If a future correction is needed, change the SQL in Git and rerun `verify`, then
`apply`; never run ad-hoc destructive SQL against the shared warehouse.
