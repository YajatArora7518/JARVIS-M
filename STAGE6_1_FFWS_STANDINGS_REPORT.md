# Stage 6.1 FFWS Standings Report

## Queries

- `FFWS overall standings`
- `FFWS overall standings official tournament`
- `FFWS overall standings Free Fire Esports`

## Result

**NOT VERIFIED**

All three searches returned no usable results in the bounded live run.
Therefore no FFWS rank, points, day, season, region, or team standings are
reported.

This is intentionally different from a search-snippet answer: unavailable
source pages cannot produce verified standings.

A separate bounded page-read check confirmed that public FFWS pages are
reachable, but reachability alone was not promoted to the failed search run's
standings result:

- Standings page read at `2026-11-16T05:14:42.915723+00:00`; one HTML table.
- Tournament page read at `2026-11-16T05:14:43.221085+00:00`; eight HTML
  tables; updated timestamp `2026-11-15T17:24:58.354Z`.

These pages were not treated as verified standings because the live query
result set did not establish the requested current scope and source
independence.

## Limitation

The existing fallback provider was unavailable or returned no usable result
for this query at the time of testing. A later live run with accessible
official/event pages is required.
