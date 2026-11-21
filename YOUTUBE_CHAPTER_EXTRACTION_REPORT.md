# YouTube Chapter Extraction Report

## Sources kept separate

1. **Native YouTube chapters:** serialized `macroMarkersListEntity` / timestamp marker payload.
2. **Description timestamps:** explicit timestamp lines in the description.
3. **Transcript timestamps:** caption segment start/duration values.

## Results

- FFWS video `MR0gAVJpbeA`: **VERIFIED** native macro-marker extraction; one chapter was returned at 14:00.
- Cricket video `xEYGib8XQNw`: no native chapter payload was returned; no chapter was fabricated.
- Description and transcript sources are labeled independently and are never reported as native chapters.

## Limitation

Native chapter payloads depend on what YouTube exposes in the public watch-page response. Missing payloads are reported as unavailable.
