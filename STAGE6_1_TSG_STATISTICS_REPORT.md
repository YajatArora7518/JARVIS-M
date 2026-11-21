# Stage 6.1 TSG Statistics Report

## Query

`TSG latest FFWS performance`

## Result

**CONFLICTING DATA / NOT VERIFIED**

Readable pages were obtained from:

- `https://www.esportsverse.live/tournaments/free-fire/free-fire-world-series-global-finals-2026/standings`
- `https://www.esportsverse.live/tournaments/free-fire/free-fire-world-series-global-finals-2026`

The bounded page-read timestamps were `2026-11-16T05:14:42.915723+00:00`
and `2026-11-16T05:14:43.221085+00:00`. The second page exposed an updated
timestamp of `2026-11-15T17:24:58.354Z`; no event date was established for
the requested TSG performance.

The pages returned structured table/text records, but the extracted records
contained conflicting values and did not provide a clean, independently
verified TSG identity/ranking result. No TSG rank, points, or latest-match
performance is asserted.

## Safety decision

The engine preserves the conflicting records and returns `CONFLICTING DATA`
instead of selecting a value. It does not confuse similarly named TSG teams
or infer a current result from an ambiguous page.
