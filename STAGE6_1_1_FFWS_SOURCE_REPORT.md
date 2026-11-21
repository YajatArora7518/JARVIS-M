# Stage 6.1.1 FFWS Source Report

## Source discovery

Reachable source:

`https://www.talkesport.com/mobile-gaming/garena-free-fire/live-ffws-2026-global-finals-day-1-points-table-check-ffws-overall-standings/`

Liquipedia and Escharts fetches returned HTTP 403. The TalkEsport page
explicitly identified FFWS 2026 Global Finals and the overall standings
context.

## Live connector result

Query: `FFWS 2026 overall standings`

- Tournament: FFWS 2026 Global Finals.
- Scope: global overall.
- After Match: 12/12.
- Example extracted row: `LOUD`, rank `1`, points `124`.
- Retrieved: `2026-11-16T06:03:43.014955+00:00` during the prior acceptance run.
- Extraction: source-specific TalkEsport standings connector.
- Verification: **HISTORICAL**; page publication/update metadata was from the
  earlier tournament stage.

The page also included TSG Pros as `20th`, `34 points` in that overall
standings context. This is not merged with the separate Knockout Phase 1
result below.
