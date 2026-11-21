# Stage 7.1.2 Voice Acceptance

## Status

**PARTIALLY VERIFIED** — the interactive harness is implemented and the
non-speech checks completed. Controlled spoken phrases and physical
speech-over-speech interruption still require user participation.

## Evidence

- Runner: `tools/stage7_1_2_voice_acceptance.py`
- Real preflight: Realtek microphone device 1, Realtek speakers device 3,
  16 kHz mono, 14 callbacks in a one-second run, no stream errors.
- In-memory capture only; no audio file was written.
- Dry-run routing classified brightness, volume, Chrome, screenshot, web
  search, and YouTube commands without execution.
- Focused voice suite: **81 passed**.
- Final focused/regression selection: **125 passed**.
- Live TTS first playback: **7901.3 ms**; completion: **15308.4 ms**.
- Python compilation and `git diff --check`: passed.

## Not verified

Acoustic wake-word success/false-positive rate, controlled multilingual
recognition, TTS latency from this runner, physical barge-in, provider
recovery, and live voice-to-tool execution.

## Rollback

Remove the new runner, its focused test, and these Stage 7.1.2 reports.
No production voice module was replaced.
