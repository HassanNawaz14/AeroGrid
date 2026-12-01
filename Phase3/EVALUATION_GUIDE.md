# Phase 3 Evaluation Guide

**Purpose:** a fast, honest reference for the Phase 3 evaluation. Use the quick-answer map to jump to any section, then quote the evidence file named there.

**Status note:** this guide is a summary. If anything conflicts, the canonical documents in [`docs/00_documentation_map.md`](docs/00_documentation_map.md) win. The final business insights report is generated at [`reports/Business_Insights_Report.pdf`](reports/Business_Insights_Report.pdf); the dashboard PBIP source is in [`deliverables/AeroGrid_PBIP/`](deliverables/AeroGrid_PBIP/). The PBIX and screenshots PDF are not present in the working tree, and the final presentation is skipped per `D3-017`.

---

## 60-second overview

Phase 3 turned the already-accepted Phase 2 warehouse into a decision-support system. It did **not** rebuild ingestion, change the star schema, add sources, or create base tables. It added a read-only analytics layer, OLAP queries, three gold reporting views, a measured indexing study, CI packaging, a Power BI dashboard, a 13-page business insights report, and one optional reliability hardening package.

Everything runs on the same real public data: **27,479 tracking positions, 178 journeys, 156 tracked vehicles, 1,754 occupancy facts, 3,658 grid cells, one observed month (2022-01), one observed site (KBTP), and one source with facts (TARTAN).**

The one rule repeated everywhere: **zero means missing coverage, not zero activity.** No synthetic rows, no forecasts, no safety or capacity claims.

---

## Quick-answer map

| If the evaluator asks... | Short answer | Go to |
|---|---|---|
| What was Phase 3? | Analytics and BI built on top of the Phase 2 warehouse, unchanged underneath | [§1](#1-scope-and-approach) |
| Which course requirements were covered? | Analytical SQL, OLAP, reporting views, optimization, dashboard, insights report, release | [§1](#1-scope-and-approach) |
| How was the work organised and approved? | Docs baseline, gates, decisions, named owners and reviewers | [§2](#2-documentation-governance-and-setup) |
| How many analytical queries? | 7 analytical + 3 OLAP = 10 read-only queries | [§3](#3-analytical-sql-wp-p3-02) |
| How were ROLLUP/CUBE proved correct? | Grand totals matched plain aggregation exactly (`DQ3-A-004 PASS`) | [§4](#4-olap-queries-wp-p3-03) |
| What are the reporting views? | `vw_monthly_traffic_growth`, `vw_vehicle_analysis`, `vw_source_performance` | [§5](#5-gold-reporting-views-wp-p3-04) |
| Did indexes improve performance? | No. Three candidates measured `NEUTRAL`; none applied | [§6](#6-query-optimization-and-indexing-wp-p3-05) |
| Where is the dashboard? | Power BI Desktop report, 3 core pages + supporting evidence pages, held with the team | [§7](#7-power-bi-dashboard-wp-p3-06) |
| Where is the final report? | 13-page `Business_Insights_Report.pdf`, generated from recorded evidence | [§7](#7-power-bi-dashboard-wp-p3-06) |
| How is release packaging controlled? | 10 MiB size guard, secret scan, manual workflow, run green on `main` | [§8](#8-ci-and-release-packaging-wp-p3-09) |
| How do you know the numbers are trustworthy? | Six analytics DQ checks, row-count reconciliation, coverage labels | [§9](#9-data-quality-coverage-and-limitations) |
| What is the FAA hardening item? | Cache + backoff + optional-airspace fallback for ArcGIS rate limits | [§10](#10-optional-hardening-faa-quota-wp-p3-h2) |
| What are the headline numbers? | See the one-table snapshot | [§11](#11-numbers-to-know) |
| What is still open? | PBIX/screenshots, final strict packaging, release acceptance; presentation skipped per `D3-017` | [§12](#12-what-remains-and-how-to-answer-status-questions) |
| Where is the evidence? | Evidence index with exact file names | [§13](#13-evidence-index) |
| Who did what? | Member roles and ownership table | [§14](#14-team-ownership) |

---

## 1. Scope and approach

**One-line answer:** Phase 3 is a consumer of the Phase 2 warehouse, not a rewrite of it.

**What was done**

- Defined Phase 3 scope: analytical SQL, OLAP queries, three reporting views, query optimization, Power BI dashboard, business insights report, and release packaging. The final presentation is skipped per `D3-017`.
- Mapped the retail-style course brief to AeroGrid meaning: revenue → observed traffic, orders → journeys, customers → vehicles/operators, products → sources, region → site, channel → source system.
- Kept the Phase 2 star schema, six dimensions, five facts, sources, cadence, and access model unchanged.
- Set the marks map: analytical SQL 10, OLAP 5, dashboard 10, insights 5 = 30%.

**Why**

The course brief uses retail terms; AeroGrid has no money, orders, or customers. The mapping preserves each requirement's intent without inventing data or changing the model.

**Who**

Documented by Member A (baseline), approved through the Phase 3 gates; all members review.

**How**

Documentation baseline, decision `D3-001` (existing warehouse), `D3-003` (term mapping), `D3-004` (view renaming).

**Evidence:** [`docs/01_phase3_scope_and_objectives.md`](docs/01_phase3_scope_and_objectives.md), [`DECISIONS.md`](DECISIONS.md)

**If asked, say:** "We built the analytics and BI layer on the accepted warehouse. We did not create new data or change the ETL."

---

## 2. Documentation, governance, and setup

**One-line answer:** Work was planned, owned, reviewed, and gated before code was merged.

**What was done**

- Created Phase 3 docs `00`–`14`, the dev plan, progress board, and decision register `D3-001`–`D3-016`.
- Recorded human prerequisites: Phase 3 authorised, Power BI Desktop confirmed, whole team presents.
- Enforced branch discipline: short-lived `phase3/wp-p3-XX-*` branches, no direct `main` work, no self-approval.
- Kept real-data and free-tier rules: no synthetic records, no local PostgreSQL, no Docker, no paid tools, no secrets in Git.

**Why**

The evaluation and the team both need a traceable answer to "who decided this, who built it, who checked it, and where is the proof?"

**Who**

Member A owned the documentation baseline and CI; Member B reviewed the baseline and views; Members C/D reviewed SQL packages; Member E owned analytics and all BI content.

**How**

Gates: P3-G0 documentation → P3-G1 human start → P3-G2 analytics/OLAP → P3-G3 views/optimization → P3-G4 dashboard/insights → P3-G5 release. Decisions are in [`DECISIONS.md`](DECISIONS.md).

**Evidence:** [`PROGRESS.md`](PROGRESS.md), [`dev_plan/`](dev_plan/README.md), [`docs/08_team_work_division.md`](docs/08_team_work_division.md)

**If asked, say:** "Every work package had an owner and two reviewers, and completion required recorded evidence."

---

## 3. Analytical SQL (WP-P3-02)

**One-line answer:** Seven read-only queries answer the traffic, vehicle, site, source, time, and coverage questions from real data.

**What was done**

| Query ID | File | Question answered |
|---|---|---|
| `QW-P3-02-01` | `01_monthly_traffic_growth.sql` | Monthly traffic and month-over-month growth |
| `QW-P3-02-02` | `02_kpi_snapshot.sql` | Headline KPI snapshot with coverage labels |
| `QW-P3-02-03` | `03_site_traffic_summary.sql` | Traffic, journeys, occupancy by site |
| `QW-P3-02-04` | `04_vehicle_activity_summary.sql` | Activity per observed vehicle |
| `QW-P3-02-05` | `05_source_performance.sql` | Volume and coverage per source system |
| `QW-P3-02-06` | `06_time_of_day_pattern.sql` | Traffic by UTC hour |
| `QW-P3-02-07` | `07_coverage_diagnostics.sql` | Unknown members, coverage gaps, observed months |

All seven ran successfully on 2026-11-18 as `aerogrid_reader` in a `READ ONLY` transaction against Neon PostgreSQL 18.7. **10 of 10 queries succeeded; 0 failed.**

**Why**

These are the course's SUM/AVG/COUNT and monthly-trend requirements, expressed in AeroGrid terms. They also form the evidence base for every dashboard KPI.

**Who**

Owner: Member E. Reviewers: Members C and D. Merged in PR #35 (`761475b`).

**How**

SQL files under `Phase3/sql/analytical/`, executed by `run_readonly_analytics.py`, with results, timestamps, row counts, and SHA-256 hashes written to an evidence Markdown file. Zero rows are labelled as missing coverage.

**Evidence:** [`evidence/analytics_run_20261118T110136Z.md`](evidence/analytics_run_20261118T110136Z.md), [`sql/README.md`](sql/README.md)

**If asked, say:** "Ten read-only queries ran as the reader role; all succeeded, and the report is timestamped and hashed."

---

## 4. OLAP queries (WP-P3-03)

**One-line answer:** ROLLUP and CUBE both reconcile exactly to the plain totals.

**What was done**

- `QW-P3-03-01`: ROLLUP across site → source category → vehicle type, producing detail, subtotal, and grand-total rows.
- `QW-P3-03-02`: CUBE across site × source system, producing all marginal combinations.
- `QW-P3-03-03`: Reconciliation query comparing plain aggregation vs ROLLUP vs CUBE.

Result: **27,479 positions and 156 distinct vehicles** in every version; all four match flags `TRUE`; **`DQ3-A-004: PASS`**.

**Why**

The brief requires OLAP operations, and a grand total that does not match the base aggregation would invalidate every BI number.

**Who**

Owner: Member E. Reviewers: Members C and D. Delivered with WP-P3-02 in PR #35.

**How**

Standard PostgreSQL `GROUP BY ROLLUP` and `GROUP BY CUBE`, run in the same reader session and captured in the same evidence file.

**Evidence:** [`evidence/analytics_run_20261118T110136Z.md`](evidence/analytics_run_20261118T110136Z.md), `Phase3/sql/olap/`

**If asked, say:** "ROLLUP and CUBE are not just present; their grand totals were proved equal to the plain query."

---

## 5. Gold reporting views (WP-P3-04)

**One-line answer:** Three stable reporting views give BI one trusted, documented source.

**What was done**

| View | Grain | Purpose |
|---|---|---|
| `vw_monthly_traffic_growth` | One row per site per UTC month | Traffic and month-over-month growth |
| `vw_vehicle_analysis` | One row per real vehicle | Observed activity and site span |
| `vw_source_performance` | One row per source system | Volume, sites, journeys, observed months |

- Verified first with **rollback** (run 44295954164): 27,479 tracking facts, 178 journeys, 1 site-month, 158 vehicle rows, 3 source rows.
- Then applied through the human-approved `H3-005` path and reader-proofed.
- Reconciliation **`DQ3-A-001: PASS`** for all three views: row counts and totals tied exactly to the facts.

**Why**

The dashboard and reports need a stable semantic layer. Repeating raw joins in every visual would risk inconsistent numbers and would expose base tables to BI.

**Who**

Owner: Member E. Reviewers: Members C/D, with a recorded Member B review. Applied under human approval.

**How**

Idempotent `CREATE OR REPLACE VIEW` DDL in `project_reporting`, explicit column lists, no synthetic rows, null-safe growth, coverage labels preserved. CI workflow verifies by default; `apply` is `main`-only and token-gated.

**Evidence:** [`evidence/gold_views_20261118T113454Z.md`](evidence/gold_views_20261118T113454Z.md), [`sql/views/README.md`](sql/views/README.md)

**If asked, say:** "We verified with rollback, applied through the approved path, and reconciled all three views to the fact counts."

---

## 6. Query optimization and indexing (WP-P3-05)

**One-line answer:** Three indexes were tested honestly; all were neutral, so none was applied.

**What was done**

- Identified three dashboard-critical query paths (`OQ-P3-05-01/02/03`).
- Created three candidate indexes inside a transaction, measured each query before/after with `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`, recorded plan, time, cost, and index size, then rolled back.
- Result (run 44397831286):
  - `OQ-P3-05-01`: 28.927 → 29.064 ms (+0.47%), cost unchanged, index 488 KiB
  - `OQ-P3-05-02`: 32.055 → 32.240 ms (+0.58%), cost unchanged, index 488 KiB
  - `OQ-P3-05-03`: 33.101 → 33.220 ms (+0.36%), cost unchanged, index 16 KiB
- Every plan was identical; every verdict is `NEUTRAL`. **No index was applied** (`D3-011`), avoiding ~992 KiB plus write maintenance for no gain.
- Produced `Indexing_Report.pdf` (verify-mode, ~6.6 KB) under `DQ3-A-006: PASS`.
- Database stayed ~71.72–71.78 MiB against a 700 MB guard.

**Why**

The brief requires an optimization study. Claiming a speed-up that was not measured would be dishonest, and applying neutral indexes would waste free-tier capacity.

**Who**

Owner: Member D. Reviewers: Members C and A. Merged through PR #39 (`6678c1a`).

**How**

Rollback-first measurement harness (`measure_indexes.py`); PDF generated only from recorded JSON (`generate_index_report.py`); apply path is `main`-only, token-gated, and aborts near the capacity guard.

**Evidence:** [`reports/Indexing_Report.pdf`](reports/Indexing_Report.pdf), [`PROGRESS.md`](PROGRESS.md), `Phase3/sql/indexes/`, `Phase3/sql/optimization/`

**If asked, say:** "The honest answer is that indexes did not help this small dataset, so we documented that and applied none."

---

## 7. Power BI dashboard (WP-P3-06)

**One-line answer:** A Power BI Desktop dashboard turns the gold views into three core decision pages plus supporting evidence pages.

**What was done**

- Approved spec `P3-BI-SPEC-001` on 2026-11-20 (`D3-012`–`D3-014`).
- Built the report over the reader role in Import mode, using reporting views and aggregates only — no raw facts, no credentials, no Service workspace.
- Core pages:
  1. Executive Overview — KPIs, monthly view, hourly rhythm, site/source coverage.
  2. Detailed Analysis — traffic/time/space plus fleet/source views (2A/2B bookmarks).
  3. Decision Brief — management decision, readiness, recommended actions, guardrails.
- Supporting pages: Cover, Coverage & Question Scorecard, ETL & Data Trust, Method & Evidence.
- Applied the KPI dictionary, coverage labels, and a Q1–Q10 scorecard: **4 partial, 1 screening-only, 5 not answerable** — no question is fully answerable from this sample.
- Recorded `DQ3-A-002` (every visual traces to a query), `DQ3-A-003` (zeros labelled), and `DQ3-A-005` (dashboard numbers match cited queries) as verified.

**Why**

The dashboard is the decision-support surface: it must show what was observed and what cannot honestly be concluded. The sample is one site, one source, one month, so safety, weather, capacity, and corridor claims are explicitly blocked.

**Who**

Sole author: Member E. Reviewers: Members A and D. Member A owns packaging, not content.

**How**

Power BI Desktop with the PostgreSQL connector, manual refresh, no auto date/time, date table, explicit coverage status measures, and page-navigation buttons. PBIX, screenshots PDF, and PBIP source are held with the team.

**Evidence:** [`docs/14_power_bi_dashboard_spec.md`](docs/14_power_bi_dashboard_spec.md), `deliverables/`

**If asked, say:** "Three core pages satisfy the brief; the extra pages expose coverage and data-trust evidence so the numbers can be defended."

### Business insights report (WP-P3-07)

**One-line answer:** The 13-page `Business_Insights_Report.pdf` turns the dashboard evidence into a management decision: buy evidence before capability.

**What was done**

- Generated the PDF from the recorded analytics, gold-view, index, and dashboard evidence; no number was typed outside the evidence set.
- Covers the executive summary, findings, coverage, Q1–Q10 scorecard, decision brief, actions, data trust, method, limits, traceability, and KPI dictionary.
- Applies the same honesty rules as the dashboard: 4 partial, 1 screening-only, 5 not-answerable questions; no safety, capacity, weather-impact, restriction-impact, or corridor claims.
- Status: `READY_FOR_REVIEW`; reviewers B and A pending. The final presentation is skipped per `D3-017`, so the report is the final evaluation document.

**Evidence:** [`reports/Business_Insights_Report.pdf`](reports/Business_Insights_Report.pdf), [`evidence/business_insights_report_20261201T180943Z.md`](evidence/business_insights_report_20261201T180943Z.md), `scripts/generate_business_insights_report.py`

**If asked, say:** "The report is evidence-generated, not hand-written; every headline number is traceable to a stored query or check, and the conclusion is to expand coverage before making operational claims."

---

## 8. CI and release packaging (WP-P3-09)

**One-line answer:** Packaging is automated, size-guarded, secret-scanned, and proven green on `main`.

**What was done**

- Added `package_artifacts.py` and the manual `wp-p3-09-package.yml` workflow.
- Enforced the 10 MiB rule (`D3-008`): under 10 MiB is committable; 10 MiB or more is routed to a separate Actions artifact and fails if Git tracks it.
- Added secret-pattern scanning; missing deliverables are reported, never fabricated.
- Added the release-notes template and artifact layout READMEs.
- Ran a dry run: `PASS_WITH_PENDING` (only the indexing report and evidence files existed at the time; BI files were honestly reported missing).
- Ran the non-strict workflow on `main`: **run 44871649279 passed** at `01a5ccb`, producing a 20.1 KB release bundle.
- Post-report dry run `2026-12-01T18:19:19Z` returned `PASS_WITH_PENDING`: the report is present and scanned clean, `final_presentation` is `SKIPPED` per `D3-017`, and only the PBIX, screenshots PDF, and release notes are missing.

**Why**

The release must be reproducible and must not commit secrets, raw data, or oversized binaries. A manual trigger prevents accidental releases.

**Who**

Owner: Member A. Reviewers: Members D and E.

**How**

Manual GitHub Actions dispatch, no database connection, no `warehouse` secrets for packaging. Strict mode is reserved for the final release run.

**Evidence:** [`evidence/packaging_dryrun_20261201T181919Z.md`](evidence/packaging_dryrun_20261201T181919Z.md), `Phase3/scripts/package_artifacts.py`, `Phase3/templates/RELEASE_NOTES.md`

**If asked, say:** "The packaging run on `main` is green, and the script refuses to commit oversized or secret-bearing files."

---

## 9. Data quality, coverage, and limitations

**One-line answer:** Six analytics checks plus Phase 2 DQ and explicit coverage labels guard every published number.

**What was done**

| Check | Rule | Result |
|---|---|---|
| `DQ3-A-001` | Gold views reconcile to fact counts | PASS (3/3 views) |
| `DQ3-A-002` | Every published KPI traces to a stored query/check | Recorded as verified |
| `DQ3-A-003` | Zero-valued KPIs carry coverage labels | Recorded as verified |
| `DQ3-A-004` | ROLLUP/CUBE grand totals equal plain aggregation | PASS |
| `DQ3-A-005` | Dashboard numbers match cited queries at capture time | Recorded as verified |
| `DQ3-A-006` | Every claimed index has a before/after EXPLAIN pair | PASS |

- Carried forward Phase 2 limitations `L-001`–`L-010` and added `L3-001`–`L3-003` (manual refresh only, small-sample growth instability, source-scoped vehicle identity).
- Key honesty rules: no weather linkage, 2D occupancy with a 60-second cap, encounter pairing needs exact timestamps, UAS is staged but not in facts, corridor views are screening only, raw archives are not in object storage.

**Why**

Missing coverage presented as zero activity would turn an absence of evidence into a false operational conclusion.

**Who**

Rules owned by Member A; checks authored with each package; BI labels enforced by Member E; Member B audited source/licence/staging integrity.

**How**

Coverage columns and status labels in every query/view; reconciliation queries; fail-closed workflows; documented limitations register.

**Evidence:** [`docs/06_data_quality_and_reports.md`](docs/06_data_quality_and_reports.md), [`docs/13_accepted_data_limitations.md`](docs/13_accepted_data_limitations.md), [`evidence/member_b_source_staging_audit.md`](evidence/member_b_source_staging_audit.md)

**If asked, say:** "We never treat empty as zero. Every zero carries a reason, and the limitations are published, not hidden."

---

## 10. Optional hardening: FAA quota (WP-P3-H2)

**One-line answer:** External FAA ArcGIS rate limits can no longer silently block scheduled ETL.

**What was done**

- Member B's audit identified HTTP 429/503 and ArcGIS error-body risks on repeated airspace fetches.
- Added `Phase2/etl/quota_mitigation.py`:
  - file-backed cache for static airspace GeoJSON (default 24-hour TTL, stale fallback)
  - exponential backoff with jitter and a retry budget
  - `AEROGRID_OPTIONAL_AIRSPACE=1` graceful-degradation mode
- Integrated into `faa_restrictions.py` and `fetch.py`.
- Added 6 unit tests; Phase 3 tests: **76 passed, 2 skipped**; relevant Phase 2 tests: **38 passed**.
- Decision `D3-016`; package marked done on 2026-11-21.

**Why**

Airspace geometry changes slowly, but repeated downloads can exhaust the free public endpoint and fail a scheduled run. Caching and backoff make the pipeline resilient without changing the data.

**Who**

Owner: Member B (HarveyWebbs / Abdullah Zia). Review closed.

**How**

Cache wrapper, retry policy, and optional-fallback flag; unit tests cover cache hit/miss/TTL/stale, backoff delays, quota detection, and fallback.

**Evidence:** `Phase2/etl/quota_mitigation.py`, [`tests/test_faa_quota_mitigation.py`](tests/test_faa_quota_mitigation.py), `docs/05_etl_pipeline.md`

**If asked, say:** "It is an optional reliability package, not a data change: cache, back off, and degrade safely when FAA quota is tight."

---

## 11. Numbers to know

All values come from the recorded evidence snapshot (data as-of 2026-11-13; analytics capture 2026-11-18).

| Item | Value |
|---|---:|
| Tracking positions | 27,479 |
| Journeys | 178 |
| Distinct vehicles with tracking | 156 (158 dimension rows; 2 UAS without facts) |
| Occupancy facts / cell-hours | 1,754 |
| Occupancy minutes | 86.40 |
| Real 2D grid cells | 3,658 |
| Observed hours | 20 of 24 |
| Active days | 2 |
| Observed months | 1 (2022-01) |
| Sites | 4 real; 1 observed (KBTP) |
| Sources | 3 rows; 1 with facts (TARTAN) |
| Detected encounters | 0 (not proof of zero) |
| Restriction activations | 0 (no historical snapshot) |
| Average altitude | 29,924.13 ft MSL |
| Average ground speed | 414.29 kts |
| Average journey duration | 145.22 s |
| Observed journey distance | 20,497.439 nm |
| Peak hour | 17:00 UTC: 3,169 positions / 16 vehicles |
| Evening share | 66.7% of positions 15:00–23:59 UTC |
| Top-10 / top-20 vehicle share | 17.8% / 28.7% |
| Database size | ~71.8 MiB (guard 700 MB) |
| Indexes applied | 0 of 3 (all `NEUTRAL`) |

**Data window:** 2022-01-01 08:09:40Z to 2022-01-02 03:59:47Z.

---

## 12. What remains and how to answer status questions

**Per the repository board (at the last recorded update):**

- `P3-G0` documentation — DONE
- `P3-G1` human prerequisites — DONE
- `P3-G2` analytical SQL + OLAP — DONE
- `P3-G3` views + optimization — DONE
- `P3-G4` dashboard + insights — IN_PROGRESS (dashboard PBIP exists; PBIX/screenshots not yet committed; report is `READY_FOR_REVIEW`)
- `P3-G5` release — IN_PROGRESS (packaging green; final strict run and release notes wait on PBIX/screenshots)

**Work packages:**

- DONE: WP-P3-00, 01, 02, 03, 04, 05, 09, and optional H2.
- Dashboard WP-P3-06: PBIP source built; PBIX and screenshots PDF remain uncommitted.
- WP-P3-07 insights report: `READY_FOR_REVIEW` (`reports/Business_Insights_Report.pdf`; evidence `evidence/business_insights_report_20261201T180943Z.md`).
- WP-P3-08 final presentation: `CANCELLED` per `D3-017`; no deck is required.
- NOT_STARTED: WP-P3-10 release acceptance, optional H1/H3/H4.
- Human follow-up: `H3-009` final `--strict` packaging and `Phase3/RELEASE_NOTES.md`.

**How to answer honestly:** "The analytical, view, optimization, and packaging work is complete. The dashboard source and final business insights report are ready; the remaining formal steps are the PBIX/screenshots, the final strict packaging run, and the human release sign-off. The final presentation is skipped per D3-017."

Do not claim the repo contains files it does not contain. Point to the local artifacts and the canonical record.

---

## 13. Evidence index

| Evidence | File |
|---|---|
| Analytical + OLAP run (10/10, `DQ3-A-004 PASS`) | [`evidence/analytics_run_20261118T110136Z.md`](evidence/analytics_run_20261118T110136Z.md) |
| Gold views verify + reconciliation (`DQ3-A-001 PASS`) | [`evidence/gold_views_20261118T113454Z.md`](evidence/gold_views_20261118T113454Z.md) |
| Indexing report | [`reports/Indexing_Report.pdf`](reports/Indexing_Report.pdf) |
| Business insights report | [`reports/Business_Insights_Report.pdf`](reports/Business_Insights_Report.pdf) |
| Business insights report evidence | [`evidence/business_insights_report_20261201T180943Z.md`](evidence/business_insights_report_20261201T180943Z.md) |
| Packaging dry run (post-report) | [`evidence/packaging_dryrun_20261201T181919Z.md`](evidence/packaging_dryrun_20261201T181919Z.md) |
| Source/licence/staging audit | [`evidence/member_b_source_staging_audit.md`](evidence/member_b_source_staging_audit.md) |
| Review sign-offs | [`evidence/member_b_review_signoffs.md`](evidence/member_b_review_signoffs.md) |
| Dashboard specification | [`docs/14_power_bi_dashboard_spec.md`](docs/14_power_bi_dashboard_spec.md) |
| Decisions | [`DECISIONS.md`](DECISIONS.md) |
| Status board | [`PROGRESS.md`](PROGRESS.md) |
| SQL catalogue (IDs, files) | [`sql/README.md`](sql/README.md) |

**Useful commands**

```powershell
python -m pytest -q Phase3/tests
python Phase3/scripts/run_readonly_analytics.py --list
python Phase3/scripts/package_artifacts.py --dry-run
```

---

## 14. Team ownership

| Member | Role | Main Phase 3 contribution |
|---|---|---|
| A | Platform / integration / release lead | Documentation baseline, CI workflows, packaging, release support, hardening lead |
| B (HarveyWebbs / Abdullah Zia) | Sources and staging | Source/licence/staging audit, review sign-offs, FAA quota hardening (H2) |
| C | Schema and dimensions | Review of analytical SQL, OLAP, views; optional SCD evaluation (H3) |
| D | Facts and performance | Query optimization + indexing report, reviews, optional marts (H4) |
| E (HassanNawaz14) | Analytics and BI | Analytical SQL, OLAP, views, dashboard, final business insights report |

**BI ownership rule:** one author (Member E) for all BI artifacts; other members review only. Member A owns packaging, not BI content.

---

## 15. Five-minute demo path

1. **Scope** — Phase 3 is an analytics/BI consumer of the Phase 2 warehouse ([§1](#1-scope-and-approach)).
2. **Analytical SQL** — show the query catalogue and the 10/10 evidence run ([§3](#3-analytical-sql-wp-p3-02)).
3. **OLAP** — show ROLLUP/CUBE output and the exact total reconciliation ([§4](#4-olap-queries-wp-p3-03)).
4. **Gold views** — show the three view names, grains, and `DQ3-A-001 PASS` ([§5](#5-gold-reporting-views-wp-p3-04)).
5. **Optimization** — open `Indexing_Report.pdf`; explain `NEUTRAL` and zero indexes applied ([§6](#6-query-optimization-and-indexing-wp-p3-05)).
6. **Dashboard** — open the PBIX; show Executive, Detailed, Decision pages; point to coverage labels and the Q1–Q10 scorecard ([§7](#7-power-bi-dashboard-wp-p3-06)).
7. **Final report** — open `Business_Insights_Report.pdf`; show the decision brief, traceability appendix, and limits page ([§7](#7-power-bi-dashboard-wp-p3-06)).
8. **Trust** — show DQ checks, limitations, and the reader role ([§9](#9-data-quality-coverage-and-limitations)).
9. **Release** — show the green packaging run and size guard ([§8](#8-ci-and-release-packaging-wp-p3-09)).
10. **Close** — state what remains honestly and note the presentation is skipped per `D3-017` ([§12](#12-what-remains-and-how-to-answer-status-questions)).

---

## 16. Do-not-say list

- Do not claim revenue, sales, customers, or products; the mapping is traffic, journeys, vehicles, and sources.
- Do not claim "zero encounters" means safe; it means no detected episodes with insufficient overlapping evidence.
- Do not claim safety, capacity, weather impact, restriction impact, or approved corridors.
- Do not claim the indexes improved performance; they measured neutral and were not applied.
- Do not claim the dashboard is real-time; refresh is manual.
- Do not claim all 10 Phase 1 business questions are answered; 4 are partial, 1 screening-only, 5 not answerable.
- Do not claim a final presentation was delivered; it is skipped per `D3-017`, and the business insights report is the final evaluation document.
- Do not claim the repo contains BI binaries if it does not; point to the team-held artifacts and the record.
