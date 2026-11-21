# Stage 6.1.1 TSG Identity Report

## Identity

- Team: TSG Pros.
- Game: Free Fire.
- Tournament: FFWS 2026 Global Finals.
- Region: India.
- Exact team identity was obtained from the match-specific TalkEsport
  article URL and article text.

## Live connector result

Query: `TSG Pros eliminated FFWS 2026`

- Stage: Knockout Phase 1.
- Rank: `21st`.
- Points: `315`.
- Qualification status: Eliminated.
- Source:
  `https://www.talkesport.com/mobile-gaming/garena-free-fire/tsg-pros-eliminated-ffws-2026-global-finals/`
- Retrieved: `2026-11-16T06:04:11.686679+00:00` during the acceptance run.
- Evidence excerpt: `TSG Pros finished 21st with 315 points`.
- Verification: **HISTORICAL**, single source.

## Conflict resolution

The same tournament coverage also exposed `TSG Pros 20th / 34 points` on the
overall standings page. The connector keeps this as
`global_finals_overall`, while `21st / 315` is `knockout_phase_1`. They are
different tournament stages and are not combined.

Other sources were blocked or non-structured in the live run, so no
cross-source verification is claimed.
