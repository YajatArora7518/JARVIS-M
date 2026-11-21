# JARVIS Stage 4.0 Baseline

## Inspection date

2026-11-15 (local workspace date)

## Files inspected

- `actions/browser_search.py`
- `actions/browser_automation.py`
- `actions/browser_control.py`
- `actions/fetch_webpage.py`
- `actions/search_preferences.py`
- `actions/web_search.py`
- `actions/web_research.py`
- `core/intent_router.py`
- `core/command_pipeline.py`
- `core/register_tools.py`
- `core/tool_registry.py`
- Existing browser, search, extraction, HUD, voice, and registry tests

## Actual environment

- Google Chrome: installed at `C:\Program Files\Google\Chrome\Application\chrome.exe`
- Microsoft Edge: installed at `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`
- Firefox: not detected
- Brave: not detected
- Chrome CDP endpoint `localhost:9222`: inactive
- No browser was launched during baseline inspection.

## Existing capabilities

- `actions/browser_automation.py` has a reusable Playwright worker and an
  existing CDP attachment path with service-page reuse.
- `actions/browser_search.py` uses the existing CDP session only and declines
  safely when CDP is unavailable.
- `actions/fetch_webpage.py` provides SSRF checks, bounded HTTP retrieval,
  article text, headings, same-origin links, dates, and bounded HTML tables.
- `actions/web_research.py` consumes extracted pages and tables, preserves
  publication/update/event/retrieval separation, and reports source-host
  counts.
- `actions/browser_control.py` contains a separate Playwright launch-oriented
  browser helper with page navigation, clicking, typing, scrolling, and
  search helpers.
- Stage 2.2 browser search preferences are independent per browser and route
  through the existing `web_search` tool.
- The runtime registry contains 73 tools.

## Confirmed gaps and limitations

- CDP is inactive, so existing-session connection, tab reuse, navigation,
  disconnection recovery, and live browser extraction are not verified.
- `browser_control.py` can launch a separate browser worker and is not yet
  unified with the Chrome-first CDP manager.
- No dedicated active-tab manager or structured browser-page intelligence
  facade is exposed through the existing tool registry.
- Edge has detection and independent preferences but no live adapter.
- Firefox and Brave are absent and cannot be live-tested.

## Preservation baseline

No application modules were changed during discovery. Existing working-tree
changes were preserved. Stage 4 work must keep the 73-tool registry, Gemini
Live, HUD, voice/audio, memory, WhatsApp, Windows controls, web search,
web research, and browser preference behavior intact.
