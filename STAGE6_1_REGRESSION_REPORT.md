# Stage 6.1 Regression Report

## Automated tests

Command:

```text
python -m pytest -q tests/test_sports_intelligence_stage6.py tests/test_youtube_stage5_intelligence.py tests/test_browser_frame_capture_stage51.py tests/test_direct_action_execution_stage51.py
```

Result: **23 passed, exit code 0**.

Focused Stage 6.1 command:

```text
python -m pytest -q tests/test_sports_intelligence_stage6.py
```

Result: **8 passed, exit code 0**.

Compilation and repository checks:

```text
python -m py_compile actions/sports_intelligence.py actions/web_search.py core/intent_router.py tests/test_sports_intelligence_stage6.py
git diff --check
```

Both completed successfully.

## Preservation

- Tool registry verification command initialized the registry and returned
  `tool_count=73` and `duplicate_count=0`.
- Existing 73-tool registry was not extended.
- No duplicate tool was introduced.
- Stage 5.1 YouTube, browser frame, direct-action, and vision files were not
  redesigned.
- No Edge integration, OCR dependency, physical voice work, or Gemini Live
  change was made.

## Live limitations

Live provider availability was partial. Results are documented separately in
the cricket, FFWS, and TSG reports and are not promoted beyond their evidence
status.
