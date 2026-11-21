# Stage 7.1.2 Live Test Results

## Status

**PARTIALLY VERIFIED**

## Verified live in this session

Command:

```powershell
python tools\stage7_1_2_voice_acceptance.py --input-device 1 --output-device 3 --duration 1 --preflight --tts --routing
```

- Input: `Microphone Array (Realtek(R) Au...)`, device 1.
- Output: `Speakers (Realtek(R) Audio)`, device 3.
- Capture: 16 kHz, mono, 0.896 seconds, 14 callbacks, no stream errors.
- Capture RMS: `0.0000344098`; peak: `0.0001831055`.
- TTS first playback: `7901.3 ms`.
- TTS completion: `15308.4 ms`.
- TTS playback completed successfully.
- Six voice routing cases classified in dry-run mode; none executed.
- No audio was saved.

## Pending physical evidence

The full command with wake-word and STT prompts is awaiting user speech.
Acoustic wake results, raw multilingual transcripts, physical barge-in,
and spoken Gemini Live interaction are not verified.
