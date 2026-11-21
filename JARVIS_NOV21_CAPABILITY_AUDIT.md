# JARVIS capability audit — 21 November 2026

| Area | Evidence available | Remaining acceptance work |
|---|---|---|
| 0. Discovery | Isolated suite and registered-tool inventory | Registered interfaces are counted separately from physical-device tests. |
| 1. Communications | WhatsApp regression suite; earlier live Vedant test verified one outgoing bubble and voice-call initiation | Message delivery, read and remote pickup were not established. |
| 2–3. Search and retrieval | Real Google results in installed Chrome for “Shiv Nadar University official website”, including https://snu.edu.in/. The configured search tool fails closed if Chrome returns no results. | Login walls and Google verification screens require normal user interaction. |
| 4. Browser | Chrome opened the ERP portal and displayed sign-in controls. The search adapter reads visible result headings from the Google page it opens. | Signed-in ERP data extraction awaits identity and actual page evidence. |
| 5. Video | Real decoding of a local synthetic MP4 in the isolated suite; multimodal tests | Acceptance on a newly selected real lecture remains separate. |
| 6. Streaming | Live-stream parsing and monitoring tests | No sustained public stream was monitored in this audit. |
| 7. Voice | Both configured Gemini model IDs accepted native-audio connections with Charon. Duplicate model aliases are skipped during reconnect. Earlier live evidence includes a transcribed synthetic Hinglish turn. | Physical listening and interruption acceptance with the user. |
| 8. Reliability | Concurrent recovery checks reserve the subsystem before probing; failure bursts now delay the next probe. Stop wakes the sleeping monitor. | An extended sleep/wake, network-loss and restart soak on the normal HUD. |
| 9. Workflows | Workflow, pause/resume and college tests | Real external actions need individual authorization and verification. |
| 9B. Academic assistant | Local timetable contains 16 sessions. Monday 12:45 CSD 1001 L4 is G201; Tuesday 14:00–16:00 PHY 1011 P9 has an unverified room. | Gmail client registration, OAuth consent, ERP sign-in, current semester applicability, official attendance and phone delivery. |

## College and recovery findings

College mailbox identity is configured as ya927@snu.edu.in. The actual connect operation stopped with OAUTH_CONFIGURATION_REQUIRED because config/college_gmail_client.user.json was absent. ERP showed a password field and sign-in text without a sign-out or attendance marker. A portal page or old sync timestamp can no longer establish a verified data sync. The local attendance file explicitly marks its source unofficial.

The notification gateway now distinguishes a queued college notification, an unavailable push provider, and confirmed delivery. It delegates desktop notifications to the college service. Unconfigured calls preserve individual fallback results. Urgency, quiet hours and a cooldown constrain the direct phone gateway; the existing college-notice worker separately persists attempts to avoid redial after restart. No outbound phone test was performed.

The tracked origin revision matched local HEAD at check time. tools/check_project_update.py checks upstream. Its optional --apply mode only fast-forwards a clean checkout. Uncommitted local work can coexist with an up-to-date commit. There is no background deployment or autonomous rewriting of broken source code.

The initial isolated run recorded 1,609 passes, 14 failures and one teardown error. The runner previously supplied an unrelated one-class timetable, replaced the synthetic video decoder with a hardware camera stub, omitted the mock WhatsApp desktop for one test and expected a forced process exit during teardown. Those fixtures were corrected. Notification assertions now distinguish queuing from delivery. Production timetable entries were checked directly, separately from fixture tests.

## Next priorities

1. Connect Google Workspace and verify one real academic notice through classification, deduplication and a desktop reminder.
2. After ERP sign-in, identify the student's official attendance table and semester. Verify course counts and timetable applicability before promoting any percentage to official.
3. Configure a mobile receiver and verified phone provider, then test delivery with one explicitly approved alert and a receipt.
4. Run a physical recovery soak, including network loss during a tool call and Windows sleep/wake. Use the results as the release gate before automatic background updates or HUD expansion.

Final isolated regression on 21 November: 1,625 passed, zero failures, 11 warnings, 73 registered tools. See PHASE1_RUN_nov21_acceptance.json. Warnings include unawaited browser coroutines and require separate follow-up.
