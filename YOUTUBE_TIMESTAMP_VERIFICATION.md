# YouTube Timestamp Verification

## Verified

The transcript timestamp helper was exercised against live public videos:

- `MR0gAVJpbeA` at 120 seconds returned nearby caption evidence beginning at 128.72 seconds and a timestamp URL ending in `t=120s`.
- `xEYGib8XQNw` at 120 seconds returned nearby caption evidence beginning at 116.72 and 118.56 seconds and a timestamp URL ending in `t=120s`.

The helper preserves segment start and duration and returns the nearest segment when no segment directly spans the requested second.

## Not claimed

Questions such as “what happened after 10 minutes,” “when was the final scoreboard shown,” and “when was TSG discussed” were not answered as factual event claims because no visual or independently corroborated event evidence was available. Transcript-nearest timestamps are not proof of a visual scoreboard.

Description chapter parsing now labels results as `YouTube description timestamp`; it does not claim native player chapter metadata.
