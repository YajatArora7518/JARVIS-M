# Stage 7.1 Voice Baseline

## Audited implementation

- Gemini Live WebSocket and realtime PCM dispatch: `main.py`.
- Microphone capture and reconnect loop: `main.py` using `sounddevice`.
- Local multilingual STT: `core/local_stt.py` using faster-whisper.
- TTS, queueing, fallback and interruption: `core/tts_engine.py`.
- Conversation controls and Hindi/Hinglish phrases: `core/voice_conversation.py`.
- PyQt6 HUD state/audio updates: `ui.py`.

The existing architecture was retained. Stage 7.1 adds dependency-free wake
matching and explicit conversation timeout state in
`core/voice_foundation.py`.

## Environment facts

- Python voice dependencies imported successfully: faster-whisper,
  google.genai, pyttsx3, pythoncom and win32com.client.
- sounddevice enumerated **31 devices**.
- Default input device index: **1**.
- Default output device index: **3**.
- Hardware capture and speech output were not exercised in this automated run.
