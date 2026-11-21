# Stage 6.1.2 Regression Report

## Targeted sports tests

```text
python -m pytest -q tests/test_sports_intelligence_stage6.py tests/test_sports_intelligence_stage611.py
```

Result: **20 passed** after the independent FFWS adapter test was added.

## Preservation, browser and search regressions

```text
python -m pytest -q tests/test_youtube_stage5_intelligence.py tests/test_browser_frame_capture_stage51.py tests/test_direct_action_execution_stage51.py tests/test_browser_intelligence_stage4.py tests/test_web_search_stage2.py tests/test_search_preferences_stage22.py tests/test_stage3_search_intelligence.py
```

Result: **87 passed** combined with the Stage 6.1.2 sports tests.

## Structural checks

- Python compilation: passed.
- `git diff --check`: passed.
- Registered tools: **73**.
- Duplicate tool names: **0**.
- No new dependency or tool was added.
