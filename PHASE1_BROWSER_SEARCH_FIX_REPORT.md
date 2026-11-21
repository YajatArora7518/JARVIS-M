# Browser search fix

Date: 2026-11-19. Decision: PARTIALLY ACCEPTED â€” Phase 1 is NOT complete; Phase 2 has NOT started.

Root cause: search_in_browser imported browser_automation_engine as engine, replacing the caller engine identifier. It now uses automation and forwards engine unchanged. Relative links resolve against the selected search URL; labels derive from the provider host. Existing Google redirect handling retained. Selectors include existing engines and YouTube video headings. Existing search preferences and provider credentials were not replaced.

Mocked URL/label tests cover Google, Bing, DuckDuckGo, Brave, Yahoo and YouTube; global and explicit preferences, invalid engines, missing CDP and forwarding are exercised. The browser path uses allow_launch=False. Live search-provider HTML/API availability is NOT verified. Real headless DOM tests run against fixture pages in fresh bundled Chromium profiles; user Chrome sessions are not used.
