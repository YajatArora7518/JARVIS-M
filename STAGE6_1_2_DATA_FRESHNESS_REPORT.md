# Stage 6.1.2 Data Freshness Report

The structured result now separates:

- `retrieval_status`: `Retrieved in current run` or `Retrieval failed`.
- `event_status`: live/completed/upcoming/historical or source-specific status.
- `evidence_status`: `CROSS-SOURCE VERIFIED`, `SINGLE SOURCE`,
  `CONFLICTING DATA` or `UNAVAILABLE`.
- `retrieved_at`, `published_at` and `updated_at`.
- Fetched source domains and independent-source count.

Current classifications:

| Dataset | Retrieval | Event/data status | Evidence |
|---|---|---|---|
| RSA vs BAN score | Retrieved in current run | Completed/day closed | CROSS-SOURCE VERIFIED |
| FFWS 2026 LOUD overall | Retrieved in current run | HISTORICAL | SINGLE SOURCE |
| TSG Knockout Phase 1 | Retrieved in current run | Eliminated/historical | CROSS-SOURCE VERIFIED |
| TSG overall 20th/34 | Retrieved in current run | Historical scope | SINGLE SOURCE |

A page retrieved today is not automatically considered current.
