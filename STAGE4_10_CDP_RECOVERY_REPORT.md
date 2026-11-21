# Stage 4.10 CDP Recovery Report

## Chrome discovery

- Actual executable: `C:\Program Files\Google\Chrome\Application\chrome.exe`
- Personal Chrome was already running and was not closed or modified.
- Microsoft Edge was detected at
  `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`.
- Firefox and Brave were not detected.

## Isolated profile and launch

- Profile: `%LOCALAPPDATA%\JARVIS\Chrome-CDP-Isolated`
- The directory existed and had no isolated Chrome process before recovery.
- Port 9222 was free before launch.
- JARVIS launched only the actual Chrome executable with:

```text
--remote-debugging-address=127.0.0.1
--remote-debugging-port=9222
--user-data-dir=%LOCALAPPDATA%\JARVIS\Chrome-CDP-Isolated
--no-first-run
--no-default-browser-check
https://example.com/
```

- Process inspection confirmed the root process and children used the isolated
  profile and the remote debugging port.
- No personal cookies, passwords, tokens, or authenticated sessions were
  copied.
- This describes the isolated profile used for the live Stage 4.10 recovery
  run. The current automatic fallback in `actions/browser_automation.py`
  uses its separately defined `JARVIS_CDP_Data` user-data directory and passes
  the resolved profile directory name as `--profile-directory`. That fallback
  path was not used for the live acceptance evidence above and must not be
  treated as equivalent isolated-profile evidence.

## CDP health

- `http://127.0.0.1:9222/json/version`: **HTTP success**
- Browser version: **Chrome/157.0.8103.51**
- Protocol version: **1.3**
- CDP was bound to `127.0.0.1`; the WebSocket endpoint is intentionally not
  reproduced in this report.
- `browser_intelligence` connected to the exact isolated session.

## Live browser acceptance

| Test | Result |
|---|---|
| Browser status | Passed; `cdp_active: true` |
| Existing tab listing | Passed; initial `example.com` tab listed |
| Existing page reuse | Passed; tab index 0 reused |
| Navigate to `https://example.com/` | Passed; title `Example Domain` |
| Visible text extraction | Passed; documentation text returned |
| Link extraction | Passed; `https://iana.org/help/example-domains` returned |
| Text search | Passed after title-aware fix; `Example Domain` found in title |
| New tab | Passed; W3Schools `HTML Tables` opened |
| Live DOM table extraction | Passed; headers and seven data rows extracted |
| Back navigation | Passed |
| Refresh | Passed |
| Final tab listing | Passed |

The table result was extracted from the live browser DOM using
`page.content()`, not from the static HTTP fetch path. Sorting, pagination,
and dynamic loading were not exercised because the selected public page did
not require them.

## Edge

Edge is installed, but no Edge CDP adapter exists. Live Edge automation and
tab handling remain **NOT VERIFIED**; only detection and preference-only
integration are confirmed.

## Voice/HUD

Automated HUD, voice, memory, and WhatsApp preservation tests passed. Physical
microphone, wake-word, Gemini Live, and spoken browser-command verification
were not performed.

## Files changed for the Stage 4.10 work

- `actions/browser_intelligence.py`
- `tests/test_browser_intelligence_stage4.py`
- `STAGE4_FINAL_REPORT.md`
- `STAGE4_TEST_RESULTS.md`
- `CHROME_SESSION_MANAGER_REPORT.md`
- This report

The list above identifies files changed for this work; it is not a claim that
all files were Git-tracked modifications. In the current working tree, this
report and several Stage 4 artifacts are untracked, so use `git status --short`
for the authoritative inventory.

## Rollback

Revert only the title-aware text-search change and its regression test if
needed. If the complete Stage 4.10 artifact is withdrawn, remove only the
Stage 4.10 additions and report-only files after reviewing the working-tree
inventory; do not remove personal Chrome data or restore the whole repository.
Because the browser intelligence and test files may be untracked, preserve
any unrelated local changes before applying a rollback.
