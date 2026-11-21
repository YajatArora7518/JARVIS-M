# Stage 7.1 Regression Report

## Final command

```text
python -m pytest -q tests/test_sports_intelligence_stage6.py tests/test_sports_intelligence_stage611.py tests/test_youtube_stage5_intelligence.py tests/test_browser_frame_capture_stage51.py tests/test_direct_action_execution_stage51.py tests/test_browser_intelligence_stage4.py tests/test_web_search_stage2.py tests/test_search_preferences_stage22.py tests/test_stage3_search_intelligence.py tests/test_voice_foundation_stage71.py tests/test_voice_chat_parity.py tests/test_voice.py tests/test_natural_reply_voice.py tests/test_voice_call_recovery.py
```

Result: **191 passed**.

Additional checks:

- Python compilation: passed.
- `git diff --check`: passed.
- Registered tools: **73**.
- Duplicate tool names: **0**.
- No new dependency or registered tool added.
- HUD, browser, YouTube, sports, search and permission regressions passed.
- In-memory wake matching benchmark: 40,000 detections, 55.916 ms total,
  1.398 microseconds average.

Warnings were limited to existing pytest return-value warnings and a Google
SDK deprecation warning; no test failures remained.

Live microphone, wake-word latency, TTS output latency and physical barge-in
remain unverified.
