# WP-11 TARTAN Fetch Integration — Technical Implementation Plan

**Prerequisite:** Human approval of `DATA_EXPANSION_DECISION_2026-12-06.md`  
**Owner:** Member B (Hamid4325)  
**Reviewers:** Member A, Member D  
**Gate:** Must complete before any historical TARTAN CI apply dispatch

---

## 1. Current Gap Analysis

WP-11 `config.py:KNOWN_SOURCES` includes `"tartan"` but:
- `fetch.py:fetch_sources()` only handles `weather`, `uas`, `airspace`
- `run.py:apply_files()` only handles `IEM`, `AWC`, `Nightjar`, `Nominal-DJI`, `FAA-Airspace`
- No TARTAN fetch function exists in `fetch.py`
- No TARTAN loader call in `run.py:apply_files()`

---

## 2. Required Changes

### 2.1 `Phase2/etl/config.py` — Add Tartan Endpoint Config

```python
# Add after line 61 (DJI_ROOT)
TARTAN_SWIFT_ROOT = (
    "https://airlab-cloud.andrew.cmu.edu:8080/swift/v1/"
    "AUTH_ac8533a83cff4d48bc8c608ad222d330/tartanaviation-adsb"
)
TARTAN_KBTP_RAW_PREFIX = "kbtp/raw/2022"  # One year of raw KBTP data
```

### 2.2 `Phase2/etl/fetch.py` — Add TARTAN Fetch Function

**New function: `fetch_tartan_kbtp_2022()`**

```python
def fetch_tartan_kbtp_2022(
    start: date,
    end: date,
    dest: Path,
) -> list[FetchedFile]:
    """
    Fetch TARTAN KBTP raw CSV files for a date range from the public Swift endpoint.
    
    The TartanAviation bucket organizes KBTP raw data as:
    kbtp/raw/2022/01/01.csv, kbtp/raw/2022/01/02.csv, etc.
    
    Each daily file contains all KBTP ADS-B positions for that UTC day.
    """
    # Implementation:
    # 1. Generate list of dates from start to end (inclusive)
    # 2. For each date, construct Swift URL: {TARTAN_SWIFT_ROOT}/{TARTAN_KBTP_RAW_PREFIX}/{MM}/{DD}.csv
    # 3. Fetch each daily CSV with _get() (retries, size limits)
    # 4. Write to dest as tartan_kbtp_YYYY-MM-DD.csv
    # 5. Return FetchedFile list with source="tartan", system="TARTAN"
    pass
```

**Integration in `fetch_sources()`:**

```python
def fetch_sources(...) -> list[FetchedFile]:
    ...
    if "tartan" in sources:
        files.extend(fetch_tartan_kbtp_2022(start, end, dest))
    ...
```

### 2.3 `Phase2/etl/run.py` — Add TARTAN Loader Branch

**In `apply_files()` function, add elif branch:**

```python
elif f.system == "TARTAN":
    counts = load_tartan(
        conn,
        f.path,
        etl_run_id=etl_run_id,
        source_manifest_id=manifest_id,
        batch_size=BATCH_SIZE,
    )
```

**Also ensure dimension refresh runs after TARTAN staging:**
- `refresh_dimensions(conn)` already called after `apply_files()` — correct order

### 2.4 `Phase2/etl/loaders.py` — Verify `load_tartan()` Compatibility

Current `load_tartan()` signature:
```python
def load_tartan(
    conn: Any,
    path: str | Path,
    *,
    etl_run_id: Any,
    source_file: str | None = None,
    source_manifest_id: int | None = None,
    batch_size: int = 1,
) -> Any:
```

This matches the call pattern — **no changes needed**.

### 2.5 `Phase2/etl/facts.py` — Verify Weather Key Resolution

`resolve_weather_key()` uses `dim_weather` populated by `dimension_loaders.weather_sql()`.
After weather ingestion (Step 2), the expanded `dim_weather` will cover 2022-01-01..2022-02-07.

**No code changes needed** — re-running `load_tartan_tracking_facts` for the expanded window will automatically resolve weather keys.

---

## 3. Weather Backfill Execution Order

### Option A: Single Combined Run (Preferred)
```
1. Fetch TARTAN (2022-01-01..2022-02-07) + Weather (same window) in ONE fetch_sources call
2. Single apply_files() transaction loads both staging tables
3. refresh_dimensions() populates dim_time (from both), dim_vehicle (from TARTAN), dim_weather (from METAR)
4. load_tartan_tracking_facts() resolves weather_key from dim_weather
```

**Requires:** `fetch_sources()` accepts multiple sources including `"tartan"` and `"weather"` together.

### Option B: Two Sequential Runs
```
Run 1: TARTAN only (populates stg_adsb_position, dim_vehicle, dim_time)
Run 2: Weather only (populates stg_weather_metar, dim_weather, extends dim_time)
Run 3: Re-run tracking facts load to backfill weather_key
```

**Simpler to implement** — uses existing WP-11 weather path unchanged.

---

## 4. Recommended Implementation Sequence

### Phase 1: TARTAN Fetch (Member B)
1. Add `TARTAN_SWIFT_ROOT`, `TARTAN_KBTP_RAW_PREFIX` to `config.py`
2. Implement `fetch_tartan_kbtp_2022()` in `fetch.py`
3. Add `"tartan"` branch in `fetch_sources()`
4. Add unit tests for TARTAN URL generation and date iteration
5. Run `python -m etl.run --sources tartan --start 2022-01-01 --end 2022-01-03 --summary-path test.md` (validate mode)

### Phase 2: TARTAN Loader Integration (Member B)
1. Add `"TARTAN"` branch in `run.py:apply_files()`
2. Verify `load_tartan()` works with WP-11 manifest/staging flow
3. Run validate mode with `--sources tartan,weather` for 3-day test window

### Phase 3: Historical Load Dispatch (Human)
1. Dispatch WP-11 `mode=apply` for TARTAN 2022-01-01..2022-02-07
2. Dispatch WP-11 `mode=apply` for Weather 2022-01-01..2022-02-07 (if separate)
3. Verify DB size, row counts, DQ results

### Phase 4: Derived Facts & Dashboard (Member E)
1. Re-run WP-07 derived facts (occupancy, encounters, grid)
2. Run WP-08 DQ re-evaluation
3. Refresh Power BI Desktop, commit PBIX/screenshots

---

## 5. Test Plan

### Unit Tests (Add to `Phase2/tests/test_wp11_run.py`)
```python
def test_fetch_tartan_url_generation():
    # Verify URL format for known dates
    assert "2022/01/01.csv" in fetch_tartan_kbtp_2022(...)

def test_fetch_tartan_date_iteration():
    # Verify correct number of daily files for a range
    pass

def test_apply_files_tartan_branch():
    # Mock fetch + load_tartan call
    pass
```

### Integration Validate Run (No DB)
```bash
cd Phase2
python -m etl.run \
  --sources tartan,weather \
  --stations KBTP,KAGC \
  --start 2022-01-01 \
  --end 2022-01-03 \
  --summary-path /tmp/test_expansion.md
```
**Expected:** 3 daily TARTAN files + 2 METAR station files fetched, preview shows accepted rows > 0 for both.

---

## 6. Capacity Guard in CI

Add to `run.py` before commit (after `finish_etl_run`):
```python
# Check database size guard
cur.execute("SELECT pg_database_size('neondb')")
db_size_bytes = cur.fetchone()[0]
db_size_mib = db_size_bytes / (1024 * 1024)
if db_size_mib > 700:
    raise RuntimeError(f"Database size {db_size_mib:.1f} MiB exceeds 700 MiB guard")
```

---

## 7. Rollback Safety

- WP-11 apply is one transaction — any failure rolls back all writes
- `CRITICAL` DQ failure (e.g., `DQ-G-001` primary source zero rows) triggers rollback
- Database size check before commit prevents guard breach
- Previous state (71.78 MiB) remains if rollback occurs

---

## 8. Files to Change

| File | Changes |
|------|---------|
| `Phase2/etl/config.py` | Add TARTAN Swift endpoint constants |
| `Phase2/etl/fetch.py` | Add `fetch_tartan_kbtp_2022()`, integrate in `fetch_sources()` |
| `Phase2/etl/run.py` | Add TARTAN branch in `apply_files()`, add DB size guard |
| `Phase2/tests/test_wp11_run.py` | Add TARTAN fetch/load unit tests |

---

## 9. Approval Checklist

- [ ] `DATA_EXPANSION_DECISION_2026-12-06.md` approved by human
- [ ] Member B implements TARTAN fetch + loader integration
- [ ] Unit tests pass (`python -m pytest Phase2/tests/test_wp11_run.py`)
- [ ] Validate mode test run passes for 3-day window
- [ ] Human authorizes CI apply dispatch for full 38-day window

---

*This implementation plan is ready for Member B to begin once the expansion decision is approved.*