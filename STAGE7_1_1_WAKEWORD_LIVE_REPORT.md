# Stage 7.1.1 Wake-Word Live Report

## Result

**NOT VERIFIED** acoustically.

The actual microphone stream was healthy, but no controlled spoken wake-word
sequence was supplied during the capture. The in-memory STT result was
ambient/noise text (`So, either this should be in the form of ...`) and did
not contain a wake phrase.

Therefore:

- Acoustic success rate: not measured.
- False activations: not measured.
- Missed activations: not measured.
- Acoustic detection latency: not measured.
- Text detector and false-positive unit tests: passed.

The existing path remains transcription-gated; idle audio is not sent to a
new wake-word cloud service.
