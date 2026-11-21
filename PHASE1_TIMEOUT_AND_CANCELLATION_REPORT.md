# Timeout and cancellation

Date: 2026-11-19. Decision: PARTIALLY ACCEPTED â€” Phase 1 is NOT complete; Phase 2 has NOT started.

Tool.execute and post-verification respect the configured deadline; workflow steps pass their remaining timeout without changing the registered tool timeout. Nested dispatch inherits the enclosing deadline. Async handlers are awaited and their asyncio timeout/cancellation becomes an explicit result.

Synchronous handlers run in daemon worker threads with eight global slots and no unbounded queue. A timeout bounds the caller wait; it DOES NOT kill the running synchronous function. execution_may_continue=True communicates this. The slot remains occupied until that worker exits; repeated hung handlers saturate and block further work. Context-local cooperative cancellation is available via execution_cancelled(); workflows/macros check it before dependencies. No hard-cancellation claim is made.

The old optimization-module timeout was caused in the guarded environment by event-loop wakeup socket creation being blocked, delaying browser initialization. The test-only socketpair exception permits the standard-library wakeup channel while external connections remain blocked. The module then completed; its remaining mocked browser test required an explicit CDP-present fixture and async element.evaluate. The complete affected module passed in PHASE1_RUN_contracts1.json.

Physical thread-affine COM/GUI handlers and indefinitely blocked native code remain live-acceptance risks. No baseline physical latency benchmark was available; no claim of zero physical latency regression. Latest synthetic measurement: {"dispatch_count": 100, "mean_ms": 0.9643680005683564, "max_ms": 1.7911000031745061, "allocated_growth_bytes": 9760, "peak_bytes": 17624, "remaining_tool_workers": []}. Allocated memory growth includes test/logging allocations, not a proven production leak rate.
