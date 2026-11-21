# Phase 0 test baseline — 2026-11-17

## Phase 0.2 update — 2026-11-17

Current final isolated run: 1063 collected/call-phase nodes, 721 passed, 80 failed/unresolved, 262 guard-blocked, zero skipped. 14 collection-error files and one timeout are additional limitations. Do not sum historical or initial-harness runs.
See PHASE02_FINAL_CLOSURE_REPORT.md and PHASE02_TEST_EVIDENCE_FINAL.json for current evidence and limitations. Earlier dated findings below remain historical.

82 test files discovered. Three non-overlapping selections executed; aggregate 227 passed, 2 failed, 2 warnings. No skipped/timeout result reported by these selections. This is a partial baseline, not the full suite.

Command 1:
python -m pytest -q tests/test_voice_foundation_stage71.py tests/test_stage3_search_intelligence.py tests/test_web_search_stage2.py tests/test_search_preferences_stage22.py tests/test_security.py tests/test_browser_intelligence_stage4.py tests/test_sports_intelligence_stage6.py --disable-warnings -p no:cacheprovider
Result: 73 passed, 1 warning in 1.77s.

Command 2:
python -m pytest -q tests/test_youtube_stage5_intelligence.py tests/test_browser_frame_capture_stage51.py tests/test_sports_intelligence_stage611.py tests/test_stage712_voice_acceptance_runner.py tests/test_web_reliability.py --disable-warnings -p no:cacheprovider
Result: 34 passed in 1.80s.

Command 3:
python -m pytest -q tests/test_security_confirmation.py tests/test_source_grounding.py tests/test_single_execution_guarantee.py tests/test_voice_chat_parity.py --disable-warnings -p no:cacheprovider
Result: 120 passed, 2 failed, 1 warning in 21.10s.

Failures:
- TestSingleExecutionGuarantee.test_app_close_command_counts: expected success for Chrome close, got false.
- TestSingleExecutionGuarantee.test_whatsapp_call_command_counts: expected legacy WHATSAPP_CALL intent, got None in expected response field.

Third selection reached live command paths despite source=test. Call telemetry reported unsuccessful contact verification and no call. Chrome-close result was unsuccessful. This reveals inadequate test isolation; no further desktop/messaging suite executed. Do not treat these tests as harmless pure unit tests or as hardware acceptance.

Historical 999/40/5 baseline and prior 42/138 search counts are not current full-suite results. No production changes made in this phase; two current failures must be reconciled per assertion before claiming they are pre-existing. Production fixes and test isolation improvements await phase approval.

Live microphone, speaker, CDP, provider, camera, GPU and soak tests: NOT RUN. Test runner acceptance tests exercise runner logic, not live hardware.


## Phase 0.1 evidence addendum — 2026-11-17

Phase 0.1 fresh guarded run: 20 passed, 0 failed, 0 skipped, 1 warning in 0.58s across four files. Exact runner and all 82 statuses in PHASE0_COMPLETE_TEST_MATRIX.md. Do not add these to earlier 227 passes: three files overlap previous selections. test_security_classification returns (bool, message), which pytest does not assert; its pass is a runner result, not policy certification. Two preliminary guard setup failures occurred before collection and count as zero tests.

