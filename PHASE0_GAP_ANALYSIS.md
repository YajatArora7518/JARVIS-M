# Phase 0 gap analysis — 2026-11-17

## Phase 0.2 update — 2026-11-17

Three isolated defect reproductions confirm macro/workflow false success and browser engine shadowing. Two static checks show timeout fields are not read in execution methods. Remaining gaps include import adapters, wrapper resolution, full schema validation and physical acceptance.
See PHASE02_FINAL_CLOSURE_REPORT.md and PHASE02_TEST_EVIDENCE_FINAL.json for current evidence and limitations. Earlier dated findings below remain historical.

Priority 0: correct workflow/macro false completion, verify authorization entry points, and review API key enforcement when externally bound. Acceptance: denied/failed tools never cause completion or success-dependent steps; unauthenticated external control denied.

Priority 1: browser_search engine parameter shadowing, Google-specific relative URL base and provider label despite configurable engine. Acceptance: actual engine string reaches builder; URLs/provider labels correct for each supported engine; absent CDP never launches Chrome.

Priority 1: enforce tool/workflow deadlines with cancellation semantics. Acceptance: timeout cannot execute late consequential actions.

Priority 1: establish isolated full baseline. Current focused tests cannot substitute for all 82 test files. Existing side-effecting tests require isolated fixtures or controlled environment, without changing production code in Phase 0.

Priority 2: true acoustic wake-word, multilingual physical STT, speech-over-speech interruption and Gemini reconnection acceptance. Text regex detection and stop-TTS tests do not establish these.

Priority 2: live browser, actual video frames, source timestamp/region consistency and sports independent corroboration. Historical acceptance is not live acceptance today.

Priority 2: redact tool args, strengthen URL/config corruption edge cases, reproduce dependencies and update stale architecture graph.

Do not rebuild existing browser_intelligence, youtube_intelligence, sports_intelligence, voice_foundation, workflow or memory modules. Extend only after approval and tests.


## Phase 0.1 evidence addendum — 2026-11-17

Phase 0.1 priorities: first establish disposable Windows test isolation and complete transitive import/mock review for 78 blocked files. Resolve lazy handlers safely. Add a future regression for security test return-value false positives only in an approved implementation phase; no assertions changed in this audit.

