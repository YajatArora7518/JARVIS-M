# YouTube Stage 5 Test Results

## Commands

```text
python -m py_compile actions/youtube_intelligence.py actions/youtube_video.py tests/test_youtube_stage5_intelligence.py
PYTHONPATH=. pytest -q tests/test_youtube_stage5_intelligence.py tests/test_study_media_contacts.py tests/test_browser_intelligence_stage4.py tests/test_search_preferences_stage22.py
python -c "from core.register_tools import default_tool_registry; print(len(default_tool_registry.list_tools()))"
```

## Results

- Compilation: **PASS**
- Stage 5 and relevant regression suite: **77 passed, 1 warning**
- Runtime tool registry: **73 tools**
- Live YouTube metadata/search/transcript smoke check: **PASS** for Python documentation query
- Live sports/esports, visual/OCR, chapter, and voice checks: **NOT VERIFIED**

The warning was an existing third-party deprecation warning from `google.genai`.

## Notes

Running pytest without the project root on `PYTHONPATH` caused environment import failures; the recorded regression command uses the project-root path explicitly. No old failures were removed or rewritten.
