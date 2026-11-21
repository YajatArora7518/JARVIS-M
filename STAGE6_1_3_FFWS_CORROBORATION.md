# Stage 6.1.3 FFWS Corroboration

## Result

**CROSS-SOURCE VERIFIED / HISTORICAL** for the FFWS 2026 Global Finals
overall standings claim that LOUD was first with 124 points.

| Source | Competition scope | LOUD | Snapshot |
|---|---|---|---|
| TalkEsport | FFWS 2026 Global Finals overall | 1st, 124 points | Match 12/12 page context |
| SportsDunia | FFWS Global Final 2026 overall, Knockout Phase 1 Day 1 | 1st, 124 points | After six games across all groups |

Sources:

- <https://www.talkesport.com/mobile-gaming/garena-free-fire/live-ffws-2026-global-finals-day-1-points-table-check-ffws-overall-standings/>
- <https://www.sportsdunia.com/esports/free-fire-ffws-global-final-2026-day-1-points-table>

Both sources were fetched successfully through the existing public-page
fetcher during the current run. They are independent domains. Their snapshot
labels differ, so the implementation preserves `global_finals_overall` and
`global_finals_day_1_overall` separately rather than merging rows or claiming
an identical timestamp.

Official Garena reporting did not expose the requested standings row in this
run. No blocked page, CAPTCHA or access restriction was bypassed.
