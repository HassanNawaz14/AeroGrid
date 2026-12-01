# Business Insights Report evidence

- Captured at (UTC): 2026-12-01T18:09:43Z
- Report: `Phase3/reports/Business_Insights_Report.pdf`
- Report bytes: 153893
- Report pages: 13
- Report SHA-256: `4fde6beede268e716c5c47fb22d16f6039589d2b62818c28b2cd2a2c937992a0`
- Analytics evidence SHA-256: `ae32e09f5be12dd50ddbcda2f9609c95deab6d5e47a92fde3069a29e1b9fc012`
- Gold-view evidence SHA-256: `79c2199f8c00e1d150ddbb169c7b5a17de03ff7a184c82a7a65ed8212c970296`
- Data as-of (UTC): 2026-11-13 12:37:21.639884+00:00
- Analytics capture (UTC): 2026-11-18T11:01:37+00:00
- Gold-view capture (UTC): 2026-11-18T11:34:54+00:00

## Checks

| Check | Result | Evidence |
|---|---|---|
| DQ3-A-001 gold views reconcile | PASS | 3/3 views; gold evidence |
| DQ3-A-002 KPI traceability | RECORDED | report Appendix A; dashboard traceability |
| DQ3-A-003 zero coverage labels | RECORDED | report pages 2–3 and Appendix B |
| DQ3-A-004 OLAP total reconciliation | PASS | QW-P3-03-03 |
| DQ3-A-005 report values match cited queries at capture | PASS | values parsed from the recorded analytics snapshot |
| DQ3-A-006 index before/after evidence | PASS | Indexing_Report.pdf; all three pairs NEUTRAL |

## Numbers used

| Number | Value | Source |
|---|---:|---|
| Tracking positions | 27,479 | QW-P3-02-02 |
| Distinct vehicles | 156 | QW-P3-02-02 |
| Journeys | 178 | QW-P3-02-02 |
| Observed sites | 1 of 4 | QW-P3-02-03 |
| Sources with facts | 1 of 3 | vw_source_performance / DQ3-A-001 |
| Observed hours | 20 of 24 | QW-P3-02-06 |
| Average altitude (ft MSL) | 29,924.13 | QW-P3-02-02 |
| Average ground speed (kts) | 414.29 | QW-P3-02-02 |
| Occupied cell-hours | 1,754 | QW-P3-02-02 |
| Occupancy minutes | 86.40 | QW-P3-02-02 |
| Evening share | 66.7% | QW-P3-02-06 |
| Peak hour | 17:00 UTC | QW-P3-02-06 |
| Detected encounters | 0 | QW-P3-02-02 |
| Unknown-weather positions | 27,479 | QW-P3-02-07 |

## Status

- WP-P3-07: READY_FOR_REVIEW.
- WP-P3-08 (final presentation): SKIPPED per D3-017; this report is the final evaluation document.
- Reviewer sign-off: pending for Member B and Member A.

## Reproduction

```powershell
python Phase3/scripts/generate_business_insights_report.py
python -m pytest -q Phase3/tests
```

The generator reads only the recorded evidence files and refuses to build when a required table, total, or DQ status is missing.
