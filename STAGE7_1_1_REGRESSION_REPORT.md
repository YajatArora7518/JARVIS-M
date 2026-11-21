# Stage 7.1.1 Regression Report

## Voice regression

```text
python -m pytest -q tests/test_voice_foundation_stage71.py tests/test_voice_chat_parity.py tests/test_voice.py tests/test_natural_reply_voice.py tests/test_voice_call_recovery.py
```

Result: **103 passed**.

## Combined prior Stage 6/Stage 5/browser/search regression

The previously executed combined Stage 7.1 command passed **191 tests**.
The Stage 7.1.1 code path was revalidated with the 103-test voice subset.

## Structural checks

- Python compilation: passed.
- `git diff --check`: passed.
- Registered tools: **73**.
- Duplicate tool names: **0**.
- No new dependency or registered tool added.

Existing pytest return-value and Google SDK deprecation warnings remain
non-failing warnings.
