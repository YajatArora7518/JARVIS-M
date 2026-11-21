# Phase 0 performance baseline — 2026-11-17

## Phase 0.2 update — 2026-11-17

Final evidence includes per-file elapsed times. test_optimization_repairs.py reached the 25-second guard limit. Parallel isolated pytest timings are audit overhead measurements, not application latency benchmarks. Hardware/provider performance remains unmeasured.
See PHASE02_FINAL_CLOSURE_REPORT.md and PHASE02_TEST_EVIDENCE_FINAL.json for current evidence and limitations. Earlier dated findings below remain historical.

Python 3.14.6. pip check: No broken requirements found. Requirements mostly unpinned, with duplicate pillow/Pillow and both Google SDK packages; compatible installed metadata does not prove clean-install reproducibility.

Measured automated suites: 73 tests in 1.77s; separate 34 tests in 1.80s. These are pytest elapsed values, not voice or model latency.

No current physical microphone-to-response, GPU, memory leak, long-session or cold model latency measurement was made. Historical Stage7_1_2 report lists 7901.3ms first TTS playback and 15308.4ms completion; those are historical, not current measurements.

Likely bottlenecks from source:
- Tool.timeout is stored but Tool.execute directly invokes the handler without enforcing a deadline.
- Workflow timeout_seconds stored; dispatch loop does not enforce it.
- Sequential provider attempts and webpage reads compound latency.
- Model warmup and TTS generation require separate cold/warm profiling.
- Main voice orchestration combines asynchronous networking, capture and UI interaction; cancellation/backpressure need dedicated measurements.

Production performance acceptance remains BLOCKED on physical and soak evidence.


## Phase 0.1 evidence addendum — 2026-11-17

Phase 0.1 guarded pure suite: 20 tests in 0.58s. This measures test overhead only; no microphone, GPU, inference, TTS, resource or browser performance accepted.

