# Stage 6.1.1 Regression Report

## Tests

```text
python -m pytest -q tests/test_sports_intelligence_stage6.py tests/test_sports_intelligence_stage611.py
```

Result: **14 passed, exit code 0**.

Combined Stage 6.1.1 and focused Stage 5.1/browser regressions:

```text
python -m pytest -q tests/test_sports_intelligence_stage6.py tests/test_sports_intelligence_stage611.py tests/test_youtube_stage5_intelligence.py tests/test_browser_frame_capture_stage51.py tests/test_direct_action_execution_stage51.py tests/test_browser_intelligence_stage4.py
```

Result: **38 passed, exit code 0**.

Search/preference regressions:

```text
python -m pytest -q tests/test_web_search_stage2.py tests/test_search_preferences_stage22.py tests/test_stage3_search_intelligence.py
```

Result: **44 passed, exit code 0**.

Compilation:

```text
python -m py_compile actions/sports_intelligence.py tests/test_sports_intelligence_stage6.py tests/test_sports_intelligence_stage611.py
```

The existing Stage 5.1 regression selection remains unchanged and was not
redesigned. No tool registration or public tool signature changed.

## Preservation

- 73-tool registry preserved.
- No duplicate tool added.
- Existing browser/CDP, YouTube, vision, desktop-control, security and OCR
  boundaries preserved.
