# Stage 4 Test Results

## Commands

```text
pytest -q tests/test_browser_intelligence_stage4.py
```

Result: **8 passed**.

```text
pytest -q tests/test_browser_intelligence_stage4.py tests/test_search_preferences_stage22.py tests/test_stage3_search_intelligence.py
```

Result: **35 passed**.

```text
pytest -q tests/test_browser_intelligence_stage4.py tests/test_search_preferences_stage22.py tests/test_stage3_search_intelligence.py tests/test_web_search_stage2.py tests/test_web_search.py tests/test_web_reliability.py tests/test_live_search_recovery.py tests/test_chrome_whatsapp_web_search.py tests/test_extended_browser_controls.py tests/test_social_chat_browser.py
```

Result: **134 passed, 1 warning**. The warning is the existing Python 3.14
Google GenAI dependency deprecation warning.

## Live verification

Browser detection was live and read-only. Chrome and Edge were detected;
Firefox and Brave were absent. The isolated Chrome process used the dedicated
profile and localhost-only CDP flags. CDP responded successfully, and live
tab listing, navigation, page extraction, text search, back/refresh, and DOM
table extraction passed.

The isolated profile path prepared for manual use was:

```text
%LOCALAPPDATA%\JARVIS\Chrome-CDP-Isolated
```

The final CDP status was:

```text
tool_count: 73
cdp_active: false
```

## Live acceptance details

- Browser version: Chrome/157.0.8103.51
- Page 1: `https://example.com/`, title `Example Domain`
- Page 2: `https://www.w3schools.com/html/html_tables.asp`, title `HTML Tables`
- Table headers: Company, Contact, Country
- Table data: seven live rows, including Alfreds Futterkiste/Germany
- Dynamic sorting and pagination: **NOT VERIFIED**

## Preservation smoke tests

Command:

```text
pytest -q tests/test_holographic_hud.py tests/test_holographic_info_hud.py tests/test_natural_reply_voice.py tests/test_memory_fallback.py tests/test_chrome_whatsapp_web_search.py
```

Result: **73 passed, 1 warning**. This verifies the selected HUD, voice,
memory, and WhatsApp regression surfaces; it is not a physical microphone or
voice-session test.

## Preservation

The runtime tool registry remains at 73 tools. Existing Stage 2.2 and Stage 3
tests pass in the selected regression suite.
