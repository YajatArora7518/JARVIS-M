# YouTube Frame Analysis Report

## Latest live verification

- **Chrome CDP:** VERIFIED at `127.0.0.1:9222` through the existing browser facade.
- **FFWS:** video `MR0gAVJpbeA`, rendered frame around `841.98s`, visible `OVERALL STANDINGS`.
- **Cricket:** video `xEYGib8XQNw`, title `Full Match Highlights | RD Champions vs United Tigers | Match 16 | Abu Dhabi T10 League 2026 | ZU1H`, rendered video duration `1241.361s`.
- Cricket frames captured at approximately `31.86s` (1,060,909 bytes), `91.72s` (703,229 bytes), and `181.66s` (880,798 bytes). The page showed `0:02 / 20:41` and the official `T10 League Official` channel.

## Gemini Vision

The corrected OpenRouter pool uses catalog-confirmed image-capable models. Actual captured images were submitted through `client.vision_from_file()`:

- FFWS result: `The visible scoreboard heading is "OVERALL STANDINGS."`
- Cricket result: visibly identified a batsman, wicketkeeper, team logos, and scoreboard text `THEEKSHANA 0-14 0.4`.

This is bounded frame analysis, not full-video understanding. The original 404 was caused by stale configured model IDs absent from the live OpenRouter model catalog.

## Implementation

`actions/browser_intelligence.py` provides bounded video-element capture; `actions/browser_control.py` routes it through the existing control path; `or_client.py` uses the current supported vision pool and rejects null textual responses.
