#!/usr/bin/env python3
"""Apply and verify the Phase 3 altitude-band reporting views (WP-P3-06 extension).

Default mode is a rollback-only verification: the writer connection creates the
three views in one transaction, reconciles their rows and measures to the Phase 2
facts, checks the reader grant, then rolls back. ``--apply`` is accepted only in
the approved protected ``warehouse`` GitHub Actions job on ``main``; it commits the
views and then opens a separate ``aerogrid_reader`` connection to prove access.

The SQL file is static and lives in Git. This script never prints a connection
string; error messages are redacted. Evidence is written to
``Phase3/evidence/altitude_views_<UTC>.md``.
"""
from __future__ import annotations

import argparse
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

import run_readonly_analytics as runner

REPO_ROOT = runner.REPO_ROOT
SQL_FILE = REPO_ROOT / "Phase3" / "sql" / "views" / "02_altitude_band_views.sql"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "Phase3" / "evidence"
VIEW_NAMES = (
    "vw_altitude_band_hourly",
    "vw_altitude_band_grid",
    "vw_altitude_band_candidates",
)
CREATE_VIEW_PATTERN = re.compile(
    r"CREATE\s+OR\s+REPLACE\s+VIEW\s+project_reporting\.(\w+)", re.IGNORECASE
)
FORBIDDEN_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|MERGE|ALTER|DROP|TRUNCATE|GRANT|REVOKE|"
    r"VACUUM|ANALYZE|CALL|DO|COPY)\b",
    re.IGNORECASE,
)
SELECT_STAR_PATTERN = re.compile(r"\bSELECT\s+\*", re.IGNORECASE)

BAND_CASE = """CASE
            WHEN f.altitude_msl_ft IS NULL THEN 8
            WHEN f.altitude_msl_ft < 0 THEN 0
            WHEN f.altitude_msl_ft < 3000 THEN 1
            WHEN f.altitude_msl_ft < 6000 THEN 2
            WHEN f.altitude_msl_ft < 10000 THEN 3
            WHEN f.altitude_msl_ft < 18000 THEN 4
            WHEN f.altitude_msl_ft < 25000 THEN 5
            WHEN f.altitude_msl_ft < 35000 THEN 6
            ELSE 7
        END"""


def assert_altitude_view_sql(sql: str, path: Path) -> None:
    """Refuse writes, multiple view shapes, or unqualified view names."""
    statements = runner.executable_statements(sql)
    if len(statements) != len(VIEW_NAMES):
        raise ValueError(
            f"{path}: expected exactly {len(VIEW_NAMES)} view statements, "
            f"found {len(statements)}"
        )
    found: list[str] = []
    body = "\n".join(statements)
    for statement in statements:
        match = CREATE_VIEW_PATTERN.match(statement.strip())
        if not match:
            raise ValueError(
                f"{path}: every statement must start with "
                "CREATE OR REPLACE VIEW project_reporting.<name>"
            )
        found.append(match.group(1))
    if tuple(found) != VIEW_NAMES:
        raise ValueError(f"{path}: view order/names are {found}, expected {VIEW_NAMES}")
    if FORBIDDEN_PATTERN.search(body):
        raise ValueError(f"{path}: write-capable keyword outside CREATE OR REPLACE VIEW")
    if SELECT_STAR_PATTERN.search(body):
        raise ValueError(f"{path}: SELECT * is not allowed; list columns explicitly")


def _scalar(cur: Any, sql: str, params: Sequence[Any] | None = None) -> Any:
    if params is None:
        cur.execute(sql)
    else:
        cur.execute(sql, params)
    return cur.fetchone()[0]


def _safe_rollback(conn: Any) -> None:
    if conn is None:
        return
    try:
        conn.rollback()
    except Exception:  # noqa: BLE001 - preserve the original failure
        pass


def _safe_close(conn: Any) -> None:
    if conn is None:
        return
    try:
        conn.close()
    except Exception:  # noqa: BLE001 - closing is best effort
        pass


def fact_baseline(cur: Any) -> dict[str, Any]:
    tracking_total = int(
        _scalar(
            cur,
            "SELECT COUNT(*)::bigint FROM project_dw.fact_vehicle_tracking "
            "WHERE site_key > 0 AND vehicle_key > 0 AND grid_key > 0",
        )
    )
    null_altitude = int(
        _scalar(
            cur,
            "SELECT COUNT(*)::bigint FROM project_dw.fact_vehicle_tracking "
            "WHERE site_key > 0 AND vehicle_key > 0 AND grid_key > 0 "
            "AND altitude_msl_ft IS NULL",
        )
    )
    hourly_groups = int(
        _scalar(
            cur,
            "SELECT COUNT(*)::bigint FROM ("
            "  SELECT DISTINCT "
            "    (f.event_ts AT TIME ZONE 'UTC')::date, "
            "    EXTRACT(HOUR FROM f.event_ts AT TIME ZONE 'UTC'), "
            "    f.site_key, f.source_system, f.grid_key, "
            f"    {BAND_CASE} "
            "  FROM project_dw.fact_vehicle_tracking f "
            "  WHERE f.site_key > 0 AND f.vehicle_key > 0 AND f.grid_key > 0"
            ") h",
        )
    )
    band_groups = int(
        _scalar(
            cur,
            "SELECT COUNT(*)::bigint FROM ("
            "  SELECT DISTINCT "
            "    f.site_key, f.source_system, f.grid_key, "
            f"    {BAND_CASE} "
            "  FROM project_dw.fact_vehicle_tracking f "
            "  WHERE f.site_key > 0 AND f.vehicle_key > 0 AND f.grid_key > 0"
            ") g",
        )
    )
    dwell_seconds = _scalar(
        cur,
        "WITH banded AS ("
        "  SELECT f.tracking_id, f.event_ts, f.time_key, f.site_key, "
        "         f.source_system, f.grid_key, f.vehicle_key, "
        f"        {BAND_CASE} AS altitude_band_order "
        "  FROM project_dw.fact_vehicle_tracking f "
        "  WHERE f.site_key > 0 AND f.vehicle_key > 0 AND f.grid_key > 0"
        "), gapped AS ("
        "  SELECT b.*, b.event_ts - LAG(b.event_ts) OVER ("
        "    PARTITION BY b.vehicle_key, b.time_key, b.grid_key, b.altitude_band_order "
        "    ORDER BY b.event_ts, b.tracking_id"
        "  ) AS observation_gap "
        "  FROM banded b"
        ") "
        "SELECT COALESCE(SUM(CASE "
        "  WHEN observation_gap > INTERVAL '0 seconds' "
        "   AND observation_gap <= INTERVAL '60 seconds' "
        "  THEN EXTRACT(EPOCH FROM observation_gap) ELSE 0 END), 0) "
        "FROM gapped",
    )
    return {
        "tracking_positions": tracking_total,
        "null_altitude": null_altitude,
        "hourly_groups": hourly_groups,
        "band_groups": band_groups,
        "dwell_seconds": dwell_seconds,
    }


def view_stats(cur: Any, name: str) -> dict[str, Any]:
    qualified = f"project_reporting.{name}"
    rows = int(_scalar(cur, f"SELECT COUNT(*)::bigint FROM {qualified}"))
    tracking = int(
        _scalar(cur, f"SELECT COALESCE(SUM(tracking_positions), 0)::bigint FROM {qualified}")
    )
    missing_altitude = int(
        _scalar(
            cur,
            f"SELECT COALESCE(SUM(positions_missing_altitude), 0)::bigint FROM {qualified}",
        )
    )
    distinct_keys = int(
        _scalar(
            cur,
            "SELECT COUNT(*)::bigint FROM ("
            + (
                "  SELECT DISTINCT date_utc, hour_utc, site_key, source_system, "
                "grid_key, altitude_band_order "
                if name == "vw_altitude_band_hourly"
                else "  SELECT DISTINCT site_key, source_system, grid_key, "
                "altitude_band_order "
            )
            + f"  FROM {qualified}"
            ") k",
        )
    )
    bad_bands = int(
        _scalar(
            cur,
            "SELECT COUNT(*)::bigint FROM ("
            "  SELECT DISTINCT altitude_band_order "
            f"  FROM {qualified}"
            ") b WHERE altitude_band_order NOT BETWEEN 0 AND 8",
        )
    )
    observed_seconds = None
    if name != "vw_altitude_band_hourly":
        observed_seconds = _scalar(
            cur,
            f"SELECT COALESCE(SUM(observed_seconds), 0) FROM {qualified}",
        )
    return {
        "rows": rows,
        "tracking_positions": tracking,
        "positions_missing_altitude": missing_altitude,
        "distinct_keys": distinct_keys,
        "bad_band_rows": bad_bands,
        "observed_seconds": observed_seconds,
    }


def reconcile(
    cur: Any,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]], bool]:
    baseline = fact_baseline(cur)
    expected_rows = {
        "vw_altitude_band_hourly": baseline["hourly_groups"],
        "vw_altitude_band_grid": baseline["band_groups"],
        "vw_altitude_band_candidates": baseline["band_groups"],
    }
    results: dict[str, dict[str, Any]] = {}
    passed = True
    for name in VIEW_NAMES:
        stats = view_stats(cur, name)
        stats["expected_rows"] = expected_rows[name]
        stats["rows_match"] = int(stats["rows"] == expected_rows[name])
        stats["tracking_match"] = int(
            stats["tracking_positions"] == baseline["tracking_positions"]
        )
        stats["altitude_match"] = int(
            stats["positions_missing_altitude"] == baseline["null_altitude"]
        )
        stats["keys_match"] = int(stats["distinct_keys"] == stats["rows"])
        stats["bands_valid"] = int(stats["bad_band_rows"] == 0)
        if name == "vw_altitude_band_hourly":
            stats["dwell_match"] = 1
        else:
            stats["dwell_match"] = int(
                stats["observed_seconds"] == baseline["dwell_seconds"]
            )
        stats["status"] = (
            "PASS"
            if (
                stats["rows_match"]
                and stats["tracking_match"]
                and stats["altitude_match"]
                and stats["keys_match"]
                and stats["bands_valid"]
                and stats["dwell_match"]
            )
            else "FAIL"
        )
        if stats["status"] != "PASS":
            passed = False
        results[name] = stats
    return baseline, results, passed


def grant_and_check_reader(cur: Any) -> None:
    for name in VIEW_NAMES:
        qualified = f"project_reporting.{name}"
        cur.execute(f"GRANT SELECT ON {qualified} TO aerogrid_reader")
        cur.execute(
            "SELECT has_table_privilege(%s, %s, %s)",
            ("aerogrid_reader", qualified, "SELECT"),
        )
        if cur.fetchone()[0] is not True:
            raise AssertionError(f"aerogrid_reader cannot SELECT {qualified}")


def reader_check(
    reader_url: str, expected_rows: dict[str, int] | None = None
) -> dict[str, Any]:
    import psycopg

    with psycopg.connect(reader_url, connect_timeout=15) as conn:
        conn.read_only = True
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '300s'")
            cur.execute("SELECT current_user, current_database(), version()")
            role, database, server = cur.fetchone()
            if str(role) != "aerogrid_reader":
                raise AssertionError(
                    f"reader connection is {role!r}, expected 'aerogrid_reader'"
                )
            view_rows: dict[str, int] = {}
            for name in VIEW_NAMES:
                qualified = f"project_reporting.{name}"
                cur.execute(
                    "SELECT has_table_privilege(current_user, %s, 'SELECT')",
                    (qualified,),
                )
                if cur.fetchone()[0] is not True:
                    raise AssertionError(f"reader cannot SELECT {qualified}")
                cur.execute(f"SELECT COUNT(*)::bigint FROM {qualified}")
                view_rows[name] = int(cur.fetchone()[0])
                if expected_rows is not None and view_rows[name] != expected_rows[name]:
                    raise AssertionError(
                        f"reader sees {view_rows[name]} rows in {qualified}, "
                        f"expected {expected_rows[name]}"
                    )
    return {
        "role": str(role),
        "database": str(database),
        "server": str(server),
        "view_rows": view_rows,
    }


def write_evidence(
    path: Path,
    captured_at: str,
    mode: str,
    label: str | None,
    writer: dict[str, Any] | None,
    baseline: dict[str, Any] | None,
    results: dict[str, dict[str, Any]] | None,
    dq3_a_007: str,
    reader: dict[str, Any] | None,
    errors: list[str],
    sql_sha: str,
) -> None:
    lines = [
        "# Phase 3 altitude-band view evidence",
        "",
        f"- Captured at (UTC): {captured_at}",
        f"- Mode: `{mode}`",
        f"- DDL file: `{SQL_FILE.relative_to(REPO_ROOT).as_posix()}`",
        f"- DDL SHA-256: `{sql_sha}`",
        "- Scope: `project_reporting.vw_altitude_band_hourly`, "
        "`vw_altitude_band_grid`, `vw_altitude_band_candidates`",
        "- Band source: measured `fact_vehicle_tracking.altitude_msl_ft`; "
        "reporting-layer derivation, not a physical 3D grid (`D3-021`).",
    ]
    if label:
        lines.append(f"- Run label: {label}")
    lines.extend(["", "## Writer connection", ""])
    if writer:
        lines.extend(
            [
                f"- Connected role: `{runner.format_value(writer.get('role'))}`",
                f"- Database: `{runner.format_value(writer.get('database'))}`",
                f"- Server: {runner.format_value(writer.get('server'))}",
                "- Transaction mode: write transaction for approved view apply"
                if mode == "apply"
                else "- Transaction mode: `ROLLBACK` (no persisted view changes)",
            ]
        )
    else:
        lines.append("_Writer connection did not complete._")

    lines.extend(["", "## Fact baseline", ""])
    if baseline:
        lines.append(
            runner.markdown_table(
                [
                    "fact_tracking_positions",
                    "fact_null_altitude",
                    "hourly_band_groups",
                    "band_cell_groups",
                    "dwell_seconds",
                ],
                [
                    (
                        baseline["tracking_positions"],
                        baseline["null_altitude"],
                        baseline["hourly_groups"],
                        baseline["band_groups"],
                        baseline["dwell_seconds"],
                    )
                ],
            )
        )
    else:
        lines.append("_Fact baseline unavailable._")

    lines.extend(["", "## DQ3-A-007 reconciliation", ""])
    if results:
        rows = []
        for name in VIEW_NAMES:
            s = results[name]
            rows.append(
                (
                    name,
                    s["rows"],
                    s["expected_rows"],
                    s["distinct_keys"],
                    s["tracking_positions"],
                    baseline["tracking_positions"] if baseline else None,
                    s["positions_missing_altitude"],
                    baseline["null_altitude"] if baseline else None,
                    s["observed_seconds"],
                    baseline["dwell_seconds"] if baseline else None,
                    s["status"],
                )
            )
        lines.append(
            runner.markdown_table(
                [
                    "view",
                    "rows",
                    "expected_rows",
                    "distinct_keys",
                    "sum_tracking",
                    "fact_tracking",
                    "missing_altitude",
                    "fact_missing_altitude",
                    "observed_seconds",
                    "fact_dwell_seconds",
                    "status",
                ],
                rows,
            )
        )
        lines.append("")
        lines.append(f"- DQ3-A-007: `{dq3_a_007}`")
    else:
        lines.append(f"- DQ3-A-007: `{dq3_a_007}`")

    lines.extend(["", "## Reader access", ""])
    if reader:
        lines.extend(
            [
                f"- Connected role: `{runner.format_value(reader['role'])}`",
                f"- Database: `{runner.format_value(reader['database'])}`",
                f"- Server: {runner.format_value(reader['server'])}",
                "- Transaction mode: `READ ONLY`",
                "",
                runner.markdown_table(
                    ["view", "reader_select", "rows"],
                    [
                        (name, "PASS", reader["view_rows"].get(name))
                        for name in VIEW_NAMES
                    ],
                ),
            ]
        )
    else:
        lines.append("- Reader access: `NOT_RUN`")

    lines.extend(["", "## Summary", ""])
    lines.append(f"- DQ3-A-007: `{dq3_a_007}`")
    lines.append(f"- Reader access: `{'PASS' if reader else 'NOT_RUN'}`")
    lines.append(f"- Errors: {len(errors)}")
    for error in errors:
        lines.append(f"  - {error}")
    lines.append(
        "- Coverage: absent band-cell rows are missing coverage, never zero activity "
        "(D3-009)."
    )
    lines.append(
        "- Q10 candidates are screening only: encounters are 2D-cell evidence, not "
        "altitude-attributed, and no route is approved (L-007)."
    )

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(
    mode: str,
    writer_url: str,
    reader_url: str | None,
    output: Path,
    label: str | None,
) -> int:
    sql = SQL_FILE.read_text(encoding="utf-8")
    assert_altitude_view_sql(sql, SQL_FILE)
    captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sql_sha = runner.sha256_file(SQL_FILE)
    writer: dict[str, Any] | None = None
    baseline: dict[str, Any] | None = None
    results: dict[str, dict[str, Any]] | None = None
    reader: dict[str, Any] | None = None
    errors: list[str] = []
    dq3_a_007 = "NOT_RUN"
    conn = None
    try:
        import psycopg

        conn = psycopg.connect(writer_url, connect_timeout=15)
        with conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '8min'")
            cur.execute(sql)
            grant_and_check_reader(cur)
            cur.execute("SELECT current_user, current_database(), version()")
            role, database, server = cur.fetchone()
            if mode == "apply" and str(role) != "aerogrid_etl":
                raise AssertionError(
                    f"apply writer is {role!r}, expected 'aerogrid_etl'"
                )
            writer = {
                "role": str(role),
                "database": str(database),
                "server": str(server),
            }
            baseline, results, passed = reconcile(cur)
            dq3_a_007 = "PASS" if passed else "FAIL"
        if mode == "apply":
            if not reader_url:
                raise RuntimeError(
                    "READONLY_DATABASE_URL is required for the reader proof in apply mode"
                )
            conn.commit()
            expected_rows = {}
            if results is not None:
                expected_rows = {
                    name: int(results[name]["rows"]) for name in VIEW_NAMES
                }
            reader = reader_check(reader_url, expected_rows or None)
        else:
            _safe_rollback(conn)
    except Exception as exc:  # noqa: BLE001 - evidence records the failure
        message = runner.redact(str(exc), writer_url)
        if reader_url:
            message = runner.redact(message, reader_url)
        errors.append(f"{type(exc).__name__}: {message}")
        dq3_a_007 = "FAIL"
        _safe_rollback(conn)
    finally:
        _safe_close(conn)

    write_evidence(
        output,
        captured_at,
        mode,
        label,
        writer,
        baseline,
        results,
        dq3_a_007,
        reader,
        errors,
        sql_sha,
    )
    try:
        display = output.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        display = str(output)
    print(f"Evidence written: {display}")
    print(f"DQ3-A-007: {dq3_a_007}")
    print(f"Reader access: {'PASS' if reader else 'NOT_RUN'}")
    print(f"Errors: {len(errors)}")
    if errors or dq3_a_007 != "PASS":
        return 1
    if mode == "apply" and reader is None:
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="commit the views and run the reader proof (approved CI on main only)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="evidence Markdown path (default: Phase3/evidence/altitude_views_<UTC>.md)",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="non-secret label stored in the evidence header",
    )
    args = parser.parse_args(argv)

    if args.apply:
        if (
            os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("WAREHOUSE_CI_APPROVED") != "true"
            or os.getenv("GITHUB_REF", "refs/heads/main") != "refs/heads/main"
        ):
            parser.error(
                "apply requires the approved protected warehouse GitHub Actions "
                "job on main (GITHUB_ACTIONS=true, WAREHOUSE_CI_APPROVED=true)"
            )
    writer_url = os.getenv("DATABASE_URL")
    if not writer_url:
        parser.error("DATABASE_URL is required in the approved CI job")
    reader_url = os.getenv("READONLY_DATABASE_URL")
    output = args.output or (
        DEFAULT_OUTPUT_DIR
        / f"altitude_views_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.md"
    )
    return run(
        "apply" if args.apply else "verify",
        writer_url,
        reader_url,
        output,
        args.label,
    )


if __name__ == "__main__":
    raise SystemExit(main())
