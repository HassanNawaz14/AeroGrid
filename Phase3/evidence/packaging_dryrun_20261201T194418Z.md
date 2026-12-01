# Phase 3 artifact packaging record

- Captured (UTC): `2026-12-01T19:44:19Z`
- Mode: `dry-run`; strict: `false`
- Environment: `local`; commit: `5a42d6a0c7369eed61d64daae9d8d226d6b84431`
- Rule: `D3-008` - commit only when < 10 MiB each; larger files are Actions artifacts
- Result: **PASS_WITH_PENDING**

## Deliverable coverage

| Key | WP | Owner | Kind | Required | Status | Files |
|---|---|---|---|---|---|---|
| `indexing_report` | WP-P3-05 | D | deliverable | yes | PRESENT | 1 |
| `dashboard_pbix` | WP-P3-06 | E | deliverable | yes | MISSING | 0 |
| `dashboard_screenshots` | WP-P3-06 | E | deliverable | yes | MISSING | 0 |
| `business_insights` | WP-P3-07 | E | deliverable | yes | PRESENT | 1 |
| `final_presentation` | WP-P3-08 | E | deliverable | no | SKIPPED | 0 |
| `release_notes` | WP-P3-09 | A | deliverable | yes | MISSING | 0 |
| `evidence_analytics` | WP-P3-02/03 | E | evidence | no | PRESENT | 1 |
| `evidence_gold_views` | WP-P3-04 | E | evidence | no | PRESENT | 1 |
| `evidence_indexes` | WP-P3-05 | D | evidence | no | MISSING | 0 |

## Files

| Path | Bytes | MiB | Route | Secret scan | SHA-256 |
|---|---:|---:|---|---|---|
| `Phase3/reports/Indexing_Report.pdf` | 6599 | 0.006 | bundle | PASS | `19a9a6f9bdb6200a2db4d2fdf927cea9f7d7279fa6deaf8d9817a516a2a0d119` |
| `Phase3/reports/Business_Insights_Report.pdf` | 153893 | 0.147 | bundle | PASS | `a4e4a8960685a9cbfeb61ce15997f6d432dea9e5692655fa8cde6caa59fb7e15` |
| `Phase3/evidence/analytics_run_20261118T110136Z.md` | 56675 | 0.054 | bundle | PASS | `ae32e09f5be12dd50ddbcda2f9609c95deab6d5e47a92fde3069a29e1b9fc012` |
| `Phase3/evidence/gold_views_20261118T113454Z.md` | 1466 | 0.001 | bundle | PASS | `79c2199f8c00e1d150ddbb169c7b5a17de03ff7a184c82a7a65ed8212c970296` |

## Findings

- No secret-pattern hits and no oversized tracked files.
- Skipped by decision: `final_presentation` (D3-020: final presentation skipped; the business insights report is the final evaluation document).
- Required deliverables not yet present: `dashboard_pbix`, `dashboard_screenshots`, `release_notes`. A missing file is reported, never created or simulated.

Secret scan limits: only uncompressed bytes are inspected, so compressed PDF streams are not decoded. Review screenshots and PDFs by eye before release.
