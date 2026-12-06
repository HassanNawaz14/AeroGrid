# Altitude-band Power BI build sheet (D3-020)

This is the Desktop procedure for the `D3-020` reporting-layer extension. It adds
three read-only reporting tables and one supporting page to the existing
`AeroGridyy.pbix`. It does not change the Phase 2 model, the three core pages, or
any raw-data rule.

## 0. Preconditions

1. The protected `wp-p3-altitude-views` workflow has run `apply` on `main` with
   `APPROVE_WP3_ALTITUDE_VIEWS`; `Phase3/evidence/altitude_views_<UTC>.md` records
   `DQ3-A-007: PASS` and `Reader access: PASS`.
2. The reader role `aerogrid_reader` can select the three new views. Do not put a
   connection string, password, or token in a file, command, screenshot, or chat.
3. Power BI Desktop is open on the approved machine with the current
   `AeroGridyy.pbix` and the existing model already refreshed once.

If the apply evidence is missing or FAIL, stop. Do not build Page 07 from an
unverified view.

## 1. Load the three views (Import mode, D3-014)

1. `Home` -> `Get data` -> `More...` -> `Database` -> `PostgreSQL database`.
2. Use the **same server and database** as the existing model. Do not create a new
   connection string.
3. Data Connectivity: `Import`.
4. Credentials: database user `aerogrid_reader`; enter the password through the
   Desktop credential prompt. Never save it in the PBIX or a text file.
5. In Navigator, select:
   - `project_reporting.vw_altitude_band_hourly` -> name it `AltitudeHourly`
   - `project_reporting.vw_altitude_band_grid` -> name it `AltitudeGrid`
   - `project_reporting.vw_altitude_band_candidates` -> name it `AltitudeCandidate`
6. `Load` (do not use DirectQuery; do not import `fact_vehicle_tracking`).

## 2. Model cleanup

Set the following types and formats, then hide technical keys from report view.

| Table | Column | Type / format |
|---|---|---|
| `AltitudeHourly` | `date_utc` | Date |
| `AltitudeHourly` | `hour_utc`, `day_of_week_iso`, `altitude_band_order` | Whole number |
| `AltitudeHourly` | `is_weekend_utc` | True/False |
| `AltitudeHourly` | `tracking_positions`, `distinct_vehicles`, `positions_missing_altitude`, `positions_missing_speed` | Whole number |
| `AltitudeHourly` | `avg_altitude_msl_ft`, `min_altitude_msl_ft`, `max_altitude_msl_ft`, `avg_ground_speed_kts`, `max_ground_speed_kts` | Decimal number, 2 dp |
| `AltitudeHourly` | `first_event_ts`, `last_event_ts` | Date/time |
| `AltitudeGrid` | `observed_hours`, `observed_cell_hours`, `observed_dates`, `tracking_positions`, `distinct_vehicles`, `positions_missing_altitude`, `positions_missing_speed`, `traffic_rank_within_site`, `low_traffic_quartile_within_site` | Whole number |
| `AltitudeGrid` | `observed_occupancy_minutes` | Decimal number, 2 dp |
| `AltitudeGrid` | `observed_seconds` | Decimal number, 2 dp (keep hidden) |
| `AltitudeCandidate` | `screening_rank_within_site`, `tracking_positions`, `distinct_vehicles`, `observed_hours`, `observed_cell_hours`, `traffic_rank_within_site`, `low_traffic_quartile_within_site`, `cell_detected_encounters`, `positions_missing_altitude` | Whole number |
| `AltitudeCandidate` | `observed_occupancy_minutes`, `observed_seconds` | Decimal number, 2 dp |

Relationships (single direction, many-to-one, active):

| From | To |
|---|---|
| `AltitudeHourly[site_key]` | `Site[site_key]` |
| `AltitudeHourly[grid_key]` | `Grid[grid_key]` |
| `AltitudeGrid[site_key]` | `Site[site_key]` |
| `AltitudeGrid[grid_key]` | `Grid[grid_key]` |
| `AltitudeCandidate[site_key]` | `Site[site_key]` |
| `AltitudeCandidate[grid_key]` | `Grid[grid_key]` |

Do not relate `AltitudeHourly` directly to `AltitudeGrid` or `AltitudeCandidate`;
their grains differ and a direct relationship creates an ambiguous filter path. Use
the shared `Site` and `Grid` dimensions.

Hide: `site_key`, `grid_key`, `altitude_band_order`, `grid_cell_id`, `lat_bin`,
`lon_bin`, `observed_seconds`, and the `positions_missing_*` technical columns.
Keep `altitude_band_name` visible and sort it by `altitude_band_order`.

## 3. Measures for Page 07

Add to the existing `_Measures` table:

```dax
Observed Positions =
SUM ( AltitudeHourly[tracking_positions] )

Observed Band-Cells =
COUNTROWS ( AltitudeGrid )

Observed Occupancy Minutes =
SUM ( AltitudeGrid[observed_occupancy_minutes] )

Unknown Altitude Positions =
CALCULATE (
    [Observed Positions],
    AltitudeHourly[altitude_band_name] = "UNKNOWN"
)

Unknown Altitude % =
DIVIDE ( [Unknown Altitude Positions], [Observed Positions] )

Observed Hours =
SUM ( AltitudeGrid[observed_hours] )
```

Format percentages as 0.0%. Do not add capacity, safety, forecast, or what-if
measures.

## 4. Build Page 07 — Altitude-Band Analysis (SUPPORTING)

Use the shared header/nav and the page map in `docs/14` Section 16.

1. `P07-STATUS`: text strip: “Q1/Q2 answered for the observed sample; Q10
   screening only. Derived bands, not a physical 3D grid.”
2. `P07-V01`: Matrix. Rows `altitude_band_name` (sort by `altitude_band_order`),
   columns `hour_utc`, values `Observed Positions`. Add `day_part_utc` as a
   slicer. Conditional formatting on the value.
3. `P07-V02`: Stacked or clustered bar. Axis `altitude_band_name`, values
   `Observed Positions` or `Observed Occupancy Minutes`. Keep `UNKNOWN`
   visible and label it “not measured, not low altitude.”
4. `P07-V03`: Bar chart. Filter `traffic_rank_within_site <= 20` or Top N 20 by
   `observed_occupancy_minutes`. Axis `altitude_band_name` + `grid_cell_id`.
5. `P07-V04`: Column chart. Axis `day_of_week_name` sorted by `day_of_week_iso`;
   values `Observed Positions`; legend `is_weekend_utc`.
6. `P07-V05`: Table. Columns `screening_rank_within_site`, `altitude_band_name`,
   `grid_cell_id`, `tracking_positions`, `distinct_vehicles`, `observed_hours`,
   `observed_occupancy_minutes`, `cell_detected_encounters`,
   `encounter_evidence_status`, `screening_status`. Sort by
   `screening_rank_within_site`.
7. `P07-V06`: text card with the method and caveats from `docs/14` Section 16.7.
8. Footer: `DATA AS OF <date>` and `Source: project_reporting.vw_altitude_band_*`.

Required labels on the page, not only in tooltips:

- “Screening only; not a connected route, not approved, no safety clearance.”
- “Encounters are 2D-cell evidence, not altitude-attributed.”
- “Zero encounter facts is not proof of no encounters.”
- “Lower-bound dwell; 60-second adjacent-sample cap.”
- “UTC-clock labels; not local solar time.”

## 5. Update Page 04 scorecard

Replace the Q1, Q2, Q4, and Q10 rows with the Section 4 statuses:

- Q1: `ANSWERED (observed sample)`
- Q2: `ANSWERED (observed sample)`
- Q4: `PARTIAL` (day-of-week added; UAS mix still absent)
- Q10: `PARTIAL` (altitude-band screening added; encounters not
  altitude-attributed)

Update the summary line to: “2 answered for the observed sample, 3 partial, 5 not
answerable.” Update the Page 03 compact scorecard the same way.

## 6. Refresh, check, and record

1. `Refresh` all queries. If any of the three views fails, stop and record the
   error; do not publish.
2. Check `Observed Positions` against the `DQ3-A-007` evidence. The sum
   must equal the fact tracking total, and the `UNKNOWN` positions must equal the
   fact null-altitude count.
3. Capture Page 07 and the updated Page 04 screenshots; add them to the
   screenshots PDF with the capture date and data-as-of.
4. Record Desktop version, PBIX size, evidence file path, and the applied view
   SHA-256 in the insights report.
5. Do not call a candidate a “corridor,” and do not claim a 3D grid, capacity,
   safety, or compliance.

## 7. Troubleshooting

| Symptom | Response |
|---|---|
| View not found in Navigator | The apply run did not commit; re-check `Phase3/evidence/altitude_views_<UTC>.md` |
| `aerogrid_reader` permission denied | The apply run did not grant or the reader role is wrong; do not use the writer role |
| `UNKNOWN` band dominates | Expected if altitude is missing; label it and do not describe it as low altitude |
| Occupancy is zero for some cells | No adjacent sample within 60 seconds; this is an observation limit, not zero traffic |
| Totals do not match evidence | Stop; do not hand-edit values. Re-run the verifier and investigate |
