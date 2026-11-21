# Stage 6 Sports Intelligence Baseline

## Stage 6.1 update

Stage 6.1 adds bounded readable-page extraction behind the existing
`web_search` route. It reuses `fetch_webpage` and the existing HTML table
extractor, preserves source/timestamp evidence, and detects conflicting
rank/points/statistic values. It does not add a tool or dependency.

Focused Stage 6.1 tests: **8 passed**.

Live status remains bounded:

- Cricket landing-page evidence was readable, but no numeric live score was
  verified.
- FFWS standings were unavailable in the live provider run.
- TSG pages were readable but conflicting, so no rank or points were asserted.

See `STAGE6_1_STRUCTURED_DATA_REPORT.md`,
`STAGE6_1_CRICKET_LIVE_VERIFICATION.md`,
`STAGE6_1_FFWS_STANDINGS_REPORT.md`, and
`STAGE6_1_TSG_STATISTICS_REPORT.md` for the evidence boundary.

## Stage 6.1.1 connector update

Source-specific adapters now recognize observed Cricbuzz match-score URLs and
TalkEsport FFWS/TSG pages. Live acceptance retrieved a Cricbuzz `327-6`
match score, FFWS overall `LOUD 1st / 124 points`, and TSG Pros Knockout
Phase 1 `21st / 315 points`. The FFWS overall and Knockout Phase 1 records
remain separate historical stages.

## Scope

Stage 6 adds a bounded sports/e-sports retrieval adapter behind the existing `web_search` tool. It does not add a tool, change tool signatures, install dependencies, implement OCR, modify Edge, or change voice routing.

## Reused architecture

- Existing provider fallback and search health handling in `actions/web_search.py`
- Existing source URLs/snippets and web freshness behavior
- Existing intent router and 73-tool registry
- Existing YouTube metadata, transcript, chapter, and browser intelligence
- Existing security and authorization pipeline

## Current behavior

Clearly identified cricket, FFWS, Free Fire, and esports queries are routed to `web_search` with `action="sports_intelligence"`. The adapter issues the original query plus official-source-oriented evidence queries, deduplicates results, annotates source priority, and explicitly leaves factual verification to readable source evidence.

## Latest verification

- Focused Stage 6 + Stage 5 regression set: **20 passed, exit 0**.
- Live `latest cricket score` retrieval: **evidence retrieved** through the existing DuckDuckGo fallback.
- Three searches ran; two returned results; five URLs remained after deduplication.
- Cross-source status: `multi_source`, including ICC and specialist cricket sources.
- No score, ranking, fixture, or player statistic was asserted from snippets alone.

## Boundaries

This baseline does not claim live score correctness, parsed standings, OCR, full-video understanding, or a new external sports API. Those require source-specific verification and separate tests.
