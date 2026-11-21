# Stage 6.1.1 Cricket Source Report

## Source discovery

- Candidate specialist source: Cricbuzz.
- Match-specific URL verified reachable:
  `https://www.cricbuzz.com/live-cricket-scores/147953/rsa-vs-ban-1st-test-bangladesh-tour-of-south-africa-2026`
- ESPNcricinfo live-score fetch was blocked with HTTP 403 in this environment.
- ICC fixtures page was reachable, but the fetched page exposed navigation and
  fixtures headings rather than a match-specific scorecard.

## Live connector result

Query: `latest cricket score South Africa Bangladesh`

- Match identity: RSA vs BAN, 1st Test.
- Score: Bangladesh `327-6`.
- Overs: `84`.
- Wickets: `6`.
- Status: day closed at stumps.
- Retrieved: `2026-11-16T06:05:09.206758+00:00`.
- Evidence excerpt: `Over 84 327-6`.
- Extraction: source-specific Cricbuzz match-score connector.
- Verification: **SINGLE SOURCE**.

The page also visibly contained Litton Das 92, Towhid Hridoy 137 and Kagiso
Rabada 17-3-51-5, but the connector does not yet promote those player figures
to a normalized statistics schema.

## Limitation

This is not an official ICC source and no independent second match-specific
source was successfully corroborated in the same run.
