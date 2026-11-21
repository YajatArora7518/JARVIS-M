# Stage 6.1.1 Live Data Acceptance

## Acceptance matrix

| Area | Result | Evidence |
|---|---|---|
| Cricket match-specific score | **PARTIALLY VERIFIED** | Cricbuzz page, Bangladesh 327-6 after 84 overs |
| Cricket player statistics | **IMPLEMENTED BUT NOT LIVE VERIFIED** | Visible on source page; not normalized by connector |
| Cricket fixtures/points table | **IMPLEMENTED BUT NOT LIVE VERIFIED** | ICC/Cricbuzz discovery performed; no structured acceptance row |
| FFWS overall standings | **VERIFIED LIVE — HISTORICAL** | TalkEsport, LOUD 1st with 124 points, Match 12/12 context |
| TSG identity/performance | **VERIFIED LIVE — HISTORICAL** | TalkEsport, TSG Pros 21st with 315 points, Knockout Phase 1 |
| Cross-source verification | **NOT VERIFIED** | Independent pages were blocked, unavailable, or stage-mismatched |

## Provider/source errors

- ESPNcricinfo direct fetch: HTTP 403.
- Liquipedia direct fetch: HTTP 403.
- Escharts direct fetch: HTTP 403.
- DuckDuckGo/DDGS fallback was intermittent; targeted queries still returned
  the Cricbuzz and TalkEsport URLs used above.

No snippet-only value was promoted to a structured live result.
