# Data Expansion Decision — Target ≥500 MB within 700 MiB Guard

**Date:** 2026-12-06  
**Status:** DRAFT — pending human approval before any CI apply dispatch  
**Author:** Member A (HassanNawaz14)  
**Related:** `L-001` (weather linkage), `L3-002` (Q3 prior month), WP-11 ingestion, Phase 3 dashboard

---

## 1. Current Warehouse State (2026-11-14 baseline)

| Metric | Value | Source |
|--------|-------|--------|
| Database size | 71.78 MiB | WP-P3-05 verify run 44397831286 |
| Tracking facts | 27,479 | `fact_vehicle_tracking` |
| Distinct vehicles | 156 | `dim_vehicle` (TARTAN-seeded) |
| Journeys | 178 | `fact_flight_journey` |
| Occupancy facts | 1,754 | `fact_airspace_occupancy` |
| Grid cells | 3,658 | `dim_spatial_grid` (wp07-g01) |
| Date window | 2022-01-01 .. 2022-01-02 (2 days) | WP-06 verifier |
| Site with tracking | KBTP only | `dim_site` |
| Weather-linked facts | 0 (`weather_key = -1`) | `DQ-C-003` = 27,479 |
| UAS facts | 0 | `L-008` |
| Encounter facts | 0 | `L-004` |
| Restriction facts | 0 | `L-005` |

**Capacity guard:** 700 MiB (Neon Free 1 GiB project limit, 300 MiB headroom)  
**Target:** ≥500 MiB to show meaningful dashboard density

---

## 2. TARTAN Source Capacity (from `docs/03_data_sources_and_licensing.md`)

| Archive | Size | Rows | Notes |
|---------|------|------|-------|
| KBTP raw 2022 | ~733 MB compressed | ~22M | Full year — **exceeds guard** |
| KBTP processed 2022 | ~345 MB | ~22M | Processed — still too large |
| WP-03 recommended window | ~95 MB uncompressed | ~609k | 2022-01-01 .. 2022-01-07 (7 days) |
| Current load (2 days) | ~13 MB estimated | 27,479 | 2022-01-01 .. 2022-01-02 |

**Extrapolated density:** ~13.7 MB/day, ~27,500 rows/day (based on current 2-day load)

---

## 3. Expansion Options (Contiguous Real TARTAN Windows)

### Option A: Extend to 7 days (WP-03 original recommendation)
- **Window:** 2022-01-01 .. 2022-01-07 (7 days total)
- **Estimated rows:** ~609,000 (adds ~581k)
- **Estimated DB growth:** +~82 MB (95 MB total raw → ~154 MB with indexes/facts)
- **Weather linkage:** 7 days of IEM METAR for KBTP/KAGC
- **Q3 status:** Still PARTIAL (no adjacent month)

### Option B: Extend to 14 days (two weeks)
- **Window:** 2022-01-01 .. 2022-01-14 (14 days)
- **Estimated rows:** ~385,000 (adds ~358k)
- **Estimated DB growth:** +~164 MB
- **Weather linkage:** 14 days of IEM METAR
- **Q3 status:** Still PARTIAL

### Option C: Extend to 21 days (three weeks) — **RECOMMENDED**
- **Window:** 2022-01-01 .. 2022-01-21 (21 days)
- **Estimated rows:** ~578,000 (adds ~550k)
- **Estimated DB growth:** +~246 MB
- **Total DB estimate:** ~318 MiB (well under 700 MiB guard)
- **Weather linkage:** 21 days of IEM METAR for KBTP/KAGC
- **Q3 status:** PARTIAL (still only January; February would be adjacent month but requires separate load)

### Option D: Full January (31 days)
- **Window:** 2022-01-01 .. 2022-01-31 (31 days)
- **Estimated rows:** ~852,000 (adds ~825k)
- **Estimated DB growth:** +~364 MB
- **Total DB estimate:** ~436 MiB (under 700 MiB guard)
- **Weather linkage:** Full January IEM METAR
- **Q3 status:** PARTIAL (February needed for true adjacent month)

### Option E: January + first week of February (38 days)
- **Window:** 2022-01-01 .. 2022-02-07 (38 days)
- **Estimated rows:** ~1,045,000 (adds ~1.02M)
- **Estimated DB growth:** +~446 MB
- **Total DB estimate:** ~518 MiB (meets ≥500 MB target, under 700 MiB guard)
- **Weather linkage:** January + 7 days February IEM METAR
- **Q3 status:** **ANSWERED for observed sample** (has adjacent month)

---

## 4. Recommended Decision: Option E (January + first week of February)

### Rationale
1. **Meets ≥500 MB target** — estimated 518 MiB with comfortable margin under 700 MiB guard
2. **Answers Q3** — provides adjacent month (February) for month-over-month growth analysis
3. **Enables Q8 weather linkage** — 38 days of real 2022 IEM METAR for KBTP/KAGC
4. **Real data only** — contiguous TARTAN KBTP archive, no synthetic records
5. **Single site** — KBTP only (KAGC georeferencing not validated per `L-002`)

### Estimated Final State (Option E)
| Metric | Current | Added | Total |
|--------|---------|-------|-------|
| Tracking facts | 27,479 | ~1,018,000 | ~1,045,000 |
| Distinct vehicles | 156 | +200-400 est. | ~350-550 |
| Journeys | 178 | ~6,000 est. | ~6,200 |
| Occupancy facts | 1,754 | ~20,000 est. | ~22,000 |
| Date window | 2 days | +36 days | 38 days (Jan 1 – Feb 7) |
| Weather-linked facts | 0 | ~1,045,000 | ~1,045,000 |
| Database size | 71.78 MiB | +~446 MiB | **~518 MiB** |

### Capacity Safety Margins
- **700 MiB guard:** 518 MiB = 74% of guard, 26% headroom
- **1 GiB Neon limit:** 518 MiB = 52% of limit
- **Object storage:** Raw TARTAN ~38 days ≈ 400 MB compressed + METAR CSVs ≈ 50 MB = ~450 MB (under 5 GiB bucket limit)

---

## 5. Weather Backfill Path (Q8 — `L-001`)

### IEM METAR Fetch Plan
- **Source:** `SRC-METAR-IEM` (Iowa Environmental Mesonet) — public domain, no API key
- **Stations:** KBTP, KAGC (configured in `config.py:STATION_SITE_CODES`)
- **Date range:** 2022-01-01 .. 2022-02-07 (38 days)
- **Report types:** Both routine (3) and special (4) — `report_type=3,4`
- **Estimated rows:** ~400 observations/day × 2 stations × 38 days ≈ 30,400 rows
- **Estimated storage:** ~15 MB in `dim_weather` + staging

### Backfill Execution
1. **WP-11 ingestion run** with `--sources weather --stations KBTP,KAGC --start 2022-01-01 --end 2022-02-07`
2. This populates `stg_weather_metar` → `dim_weather` (via `dimension_loaders.weather_sql()`)
3. **Weather key backfill** on existing `fact_vehicle_tracking`:
   - Requires a new derived-fact step or updated `load_tartan_tracking_facts` pass
   - Uses `resolve_weather_key()` with `DEFAULT_WEATHER_WINDOW_SEC = 3600`
   - Can be done in same transaction as TARTAN fact reload or as separate step

### Limitation
- `L-001` will move from "27,479 unknown" to "~1,045,000 linked" for the expanded window
- Pre-expansion facts (if any remain) still have `weather_key = -1`
- KAGC weather will be staged but no tracking facts exist for KAGC yet

---

## 6. Q3 Second Month Data (Month-over-Month Growth)

### Current State
- `vw_monthly_traffic_growth` returns `mom_growth_status = 'NO_PRIOR_MONTH'`
- Only 2022-01 observed

### After Option E Expansion
- 2022-01: ~852,000 positions (31 days)
- 2022-02: ~193,000 positions (7 days, partial month)
- `vw_monthly_traffic_growth` will compute growth for 2022-02 vs 2022-01
- Status becomes `COMPUTED` (with caveat: February is partial month)
- Dashboard Q3 label: `PARTIAL` → `ANSWERED (observed sample, partial Feb)`

---

## 7. Implementation Sequence (All via CI `warehouse` job)

### Step 1: TARTAN Historical Load (WP-11 `initial` mode or bounded `apply`)
```bash
# Dispatch WP-11 workflow with:
#   mode=apply
#   confirm=APPROVE_WP11_APPLY
#   sources=tartan (not in current sources; needs config addition)
#   start=2022-01-01
#   end=2022-02-07
```

**Gap:** Current WP-11 `KNOWN_SOURCES` = `{"weather", "uas", "airspace", "tartan"}` but `fetch_sources()` only handles weather/uas/airspace. Need to add TARTAN fetch path to `fetch.py` and `run.py`.

### Step 2: Weather Ingestion (WP-11 existing path)
```bash
# Dispatch WP-11 workflow with:
#   mode=apply
#   confirm=APPROVE_WP11_APPLY
#   sources=weather
#   stations=KBTP,KAGC
#   start=2022-01-01
#   end=2022-02-07
```

### Step 3: Weather Key Backfill
- Option A: Re-run `load_tartan_tracking_facts` for expanded window with weather lookups active
- Option B: Add `UPDATE fact_vehicle_tracking SET weather_key = ...` step in derived facts
- **Preferred:** Re-run tracking facts load in same transaction (idempotent, `ON CONFLICT DO NOTHING`)

### Step 4: Derived Facts Rebuild (WP-07)
- Re-run `derive_and_insert` for occupancy, encounters, grid
- Will now have weather-linked tracking for encounter/occupancy enrichment

### Step 5: DQ Re-evaluation (WP-08)
- `DQ-C-003` (weather linkage) should drop from 27,479 to near 0 for new facts
- `DQ-G-002` (weather coverage) flips from WARN to PASS

### Step 6: Dashboard Refresh (WP-P3-06)
- Power BI Desktop manual refresh with `aerogrid_reader`
- PBIX now shows expanded data density

---

## 8. Required Code Changes (Before CI Dispatch)

### 8.1 Add TARTAN to WP-11 Fetch (`Phase2/etl/fetch.py`)
- Add `fetch_tartan()` function using the public Swift endpoint
- Integrate into `fetch_sources()` when `"tartan" in sources`
- Handle pagination/authentication per TartanAviation download script

### 8.2 Add TARTAN Loader to WP-11 Run (`Phase2/etl/run.py`)
- Import `load_tartan` from `loaders.py`
- Add branch in `apply_files()` for `f.system == "TARTAN"`
- Ensure dimension refresh runs after TARTAN staging load

### 8.3 Config Updates (`Phase2/etl/config.py`)
- Add Tartan Swift endpoint URL and bucket path
- Add TARTAN to `DEFAULT_SOURCES` if desired, or keep manual dispatch only

### 8.4 Weather Backfill Integration
- Ensure `dimension_loaders.refresh_dimensions()` runs after weather staging
- Verify `resolve_weather_key()` in `facts.py` uses expanded `dim_weather`

---

## 9. Acceptance Criteria for This Expansion

| Criterion | Target | Verification |
|-----------|--------|--------------|
| Database size | ≥500 MiB, <700 MiB | `pg_database_size('neondb')` in CI summary |
| Tracking facts | ≥1,000,000 | `count(*) FROM fact_vehicle_tracking` |
| Weather-linked facts | >95% of tracking | `count(*) WHERE weather_key != -1` |
| Date window | 38 days (Jan 1 – Feb 7) | `min/max(event_ts) FROM fact_vehicle_tracking` |
| Q3 growth status | `COMPUTED` (partial Feb) | `vw_monthly_traffic_growth.mom_growth_status` |
| DQ-C-003 | <5% unknown weather | WP-08 DQ run summary |
| No synthetic rows | 0 | All source_record_id trace to real TARTAN/IEM |
| Reader access | PASS | WP-11 reader-check job |

---

## 10. Human Approval Required

This decision changes:
- **Source scope:** Adds historical TARTAN bulk load (previously only 2-day sample)
- **Cadence:** One-time historical backfill, not weekly
- **Volume:** ~38× current tracking fact count
- **Database size:** 71.78 MiB → ~518 MiB (7× increase)

**Do not dispatch any CI apply runs until this decision is approved.**

### Approval Checklist
- [ ] Option E (Jan 1 – Feb 7) window approved
- [ ] TARTAN fetch/load code changes authorized (Member B)
- [ ] Weather backfill for 38-day window approved
- [ ] Database size increase to ~518 MiB accepted (under 700 MiB guard)
- [ ] CI apply dispatch authorized for Steps 1-4 above

---

## 11. Rollback / Safety Plan

If any step exceeds capacity or fails DQ:
1. WP-11 apply runs are transactional — `CRITICAL` DQ failure rolls back entire ingestion
2. `pg_database_size` checked before commit; abort if >700 MiB
3. Previous warehouse state (71.78 MiB, 27k facts) remains queryable
4. Expansion can be retried with smaller window (e.g., Option C: 21 days = ~318 MiB)

---

## 12. Next Actions (Upon Approval)

1. **Member B:** Implement TARTAN fetch in `fetch.py` and loader integration in `run.py`
2. **Member A:** Update `config.py` with Tartan endpoint; add regression tests
3. **Human:** Dispatch WP-11 `mode=apply` for TARTAN load (Step 1)
4. **Human:** Dispatch WP-11 `mode=apply` for weather backfill (Step 2)
5. **Member E:** Trigger derived facts rebuild and DQ re-evaluation
6. **Member E:** Refresh Power BI Desktop and commit PBIX/screenshots

---

*This decision document must be approved by the human before any implementation or CI dispatch. Record approval in `Phase2/DECISIONS.md` with a new `D-###` entry.*