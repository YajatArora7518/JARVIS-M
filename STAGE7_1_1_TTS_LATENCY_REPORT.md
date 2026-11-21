# Stage 7.1.1 TTS Latency Report

## Result

**VERIFIED LIVE** for configured output playback and cancellation.

Output device: `Speakers (Realtek(R) Audio)`, device index `3`.

Short configured TTS response:

- Queued: successful.
- First playback detected: **6161.6 ms**.
- Playback completion: **9410.0 ms**.
- Final speaking state: idle.
- Final playback state: idle.

Physical cancellation test:

- Actual playback started.
- `barge_in_stop()` to idle: **235.2 ms**.
- Final speaking/playback state: idle.

The latency includes the configured provider/rendering path and is not a
generic hardware-only latency. Provider-failure fallback was not forced.
