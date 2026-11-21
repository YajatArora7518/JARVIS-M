# YouTube Stage 5.1 Live Verification

## Live searches

The existing `search_video_metadata` and `fetch_video_metadata` paths were used with live HTTPS requests:

| Query | Result | Metadata |
|---|---|---|
| `official esports tournament video` | **VERIFIED** | FFWS Global Finals video `eJpwN4CSxIM`, Free Fire India Esports, 15,242 seconds, published 2026-11-14 |
| `Free Fire World Series match ranking` | **VERIFIED** | FFWS ranking result `4FjLnSsmsMQ`, Free Fire Esports Official, 276 seconds, published 2026-11-02 |
| `official cricket highlights` | **VERIFIED** | Abu Dhabi T10 highlight `xEYGib8XQNw`, T10 League Official, 1,241 seconds, published 2026-11-14 |

Metadata was retrieved from the corresponding public watch pages. “Official” is reported from the returned channel identity and title; it is not an independent ownership assertion.

## Transcript checks

- FFWS video `MR0gAVJpbeA`: English transcript, 6,224 ordered segments.
- Cricket video `xEYGib8XQNw`: English transcript, 441 ordered segments.
- Timestamp lookup at 120 seconds returned nearby caption evidence and a YouTube timestamp URL for both videos.
- Captions were retrieved through `youtube-transcript-api`; no transcript was fabricated.

Independent rendered-caption comparison was **NOT VERIFIED** because CDP port 9222 was unavailable during this run.

## Browser and visual status

The isolated Chrome CDP endpoint at `127.0.0.1:9222` was unavailable. No Chrome process was launched, no personal profile was touched, and no browser retry loop was used.

Frame capture through the live player, Gemini Vision analysis, OCR, scoreboard extraction, and physical voice/HUD verification are **NOT VERIFIED**.

## Limitations

Search metadata does not independently prove ownership, official status, complete viewing, or visual scoreboard facts. Sports claims require timestamped visual evidence and official-source corroboration.
