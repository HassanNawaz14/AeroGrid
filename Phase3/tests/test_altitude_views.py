from __future__ import annotations

from pathlib import Path

import pytest

import verify_altitude_views as altitude

PHASE3_ROOT = Path(__file__).resolve().parents[1]
VIEWS_ROOT = PHASE3_ROOT / "sql" / "views"


def _sql() -> str:
    return (VIEWS_ROOT / "02_altitude_band_views.sql").read_text(encoding="utf-8")


def test_expected_altitude_views_exist_and_are_ordered() -> None:
    assert sorted(path.name for path in VIEWS_ROOT.glob("*.sql")) == [
        "01_gold_views.sql",
        "02_altitude_band_views.sql",
    ]
    assert altitude.VIEW_NAMES == (
        "vw_altitude_band_hourly",
        "vw_altitude_band_grid",
        "vw_altitude_band_candidates",
    )


def test_altitude_ddl_is_read_only_three_views_and_column_explicit() -> None:
    altitude.assert_altitude_view_sql(_sql(), altitude.SQL_FILE)


def test_altitude_views_define_nine_ordered_bands_and_unknown() -> None:
    sql = _sql()
    assert sql.count("Grain:") == 3
    assert sql.count("'UNKNOWN'") == 2
    assert sql.count("'BELOW 0 ft MSL'") == 2
    assert sql.count("'35000+ ft MSL'") == 2
    assert "altitude_band_order NOT BETWEEN 0 AND 8" not in sql
    assert "WHEN f.altitude_msl_ft IS NULL THEN 8" in sql


def test_altitude_views_keep_coverage_labels_and_no_zero_claims() -> None:
    sql = _sql()
    assert "NO_ENCOUNTER_FACTS_RECORDED - not proof of no encounters" in sql
    assert "ENCOUNTERS_ARE_2D_CELL_LEVEL - not altitude-attributed" in sql
    assert "SCREENING_ONLY - observed band-cell, not an approved corridor" in sql
    assert "UNKNOWN_ALTITUDE - not low altitude and not a measured layer" in sql
    assert "D3-009" in sql
    assert "D3-021" in sql
    assert "L-007" in sql
    assert "INTERVAL '60 seconds'" in sql
    assert "project_staging" not in sql
    assert "generate_series" not in sql


def test_altitude_views_document_grain_and_dq() -> None:
    sql = _sql()
    assert "DQ3-A-001" in sql
    assert "DQ3-A-002" in sql
    assert "DQ3-A-003" in sql
    assert "DQ3-A-007" in sql


def test_hourly_view_has_day_night_and_day_of_week() -> None:
    sql = _sql()
    assert "DAY_UTC_CLOCK" in sql
    assert "NIGHT_UTC_CLOCK" in sql
    assert "day_of_week_name" in sql
    assert "is_weekend_utc" in sql


def test_hourly_banded_cte_keeps_event_ts_for_min_max() -> None:
    sql = _sql()
    hourly = sql.split("vw_altitude_band_hourly", 1)[1].split(
        "CREATE OR REPLACE VIEW", 1
    )[0]
    assert "f.event_ts," in hourly
    assert "MIN(b.event_ts)" in hourly
    assert "MAX(b.event_ts)" in hourly


def test_grid_occupancy_status_uses_dwell_alias() -> None:
    sql = _sql()
    assert "a.observed_seconds" not in sql
    assert "COALESCE(w.observed_seconds, 0) > 0" in sql


def test_grid_view_has_dwell_and_rankings() -> None:
    sql = _sql()
    assert "observed_seconds" in sql
    assert "observed_occupancy_minutes" in sql
    assert "LAG(b.event_ts) OVER" in sql
    assert "ROW_NUMBER() OVER" in sql
    assert "NTILE(4) OVER" in sql


def test_candidate_view_is_screening_only_and_encounter_labeled() -> None:
    sql = _sql()
    assert "cell_detected_encounters" in sql
    assert "screening_rank_within_site" in sql
    assert "fact_close_encounter" in sql


def test_static_guard_rejects_writes_and_select_star() -> None:
    sql = _sql()
    with pytest.raises(ValueError, match="expected exactly"):
        altitude.assert_altitude_view_sql(
            sql + "\nDROP VIEW project_reporting.vw_altitude_band_grid;\n",
            altitude.SQL_FILE,
        )
    with pytest.raises(ValueError, match="SELECT \\*"):
        altitude.assert_altitude_view_sql(
            sql.replace("    a.date_utc,\n", "    *\n", 1),
            altitude.SQL_FILE,
        )


def test_verifier_rolls_back_by_default_and_reads_as_reader() -> None:
    source = (PHASE3_ROOT / "scripts" / "verify_altitude_views.py").read_text(
        encoding="utf-8"
    )
    assert "conn.rollback()" in source
    assert "conn.read_only = True" in source
    assert "aerogrid_reader" in source
    assert "APPROVE_WP3_ALTITUDE_VIEWS" in (
        PHASE3_ROOT.parent / ".github" / "workflows" / "wp-p3-altitude-views.yml"
    ).read_text(encoding="utf-8")


def test_apply_is_blocked_outside_approved_main_ci(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (
        "GITHUB_ACTIONS",
        "WAREHOUSE_CI_APPROVED",
        "GITHUB_REF",
    ):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as exc:
        altitude.main(["--apply"])
    assert exc.value.code == 2


def test_ddl_parses_with_pglast_when_available() -> None:
    pglast = pytest.importorskip("pglast")
    pglast.parse_sql(_sql())
