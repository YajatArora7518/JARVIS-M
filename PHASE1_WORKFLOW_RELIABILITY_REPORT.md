# Workflow and macro reliability

Date: 2026-11-19. Decision: PARTIALLY ACCEPTED â€” Phase 1 is NOT complete; Phase 2 has NOT started.

Before: run_macro marked any registry return COMPLETED; run_workflow set success=True without inspecting the result. After: strict result_status classification blocks downstream work on FAILED, UNKNOWN, BLOCKED, CANCELLED or TIMED_OUT, preserving completed steps and exact failed_step. Partial work is PARTIALLY_COMPLETED with a separate failure_status. Empty sequences remain successful no-ops.

Retries require explicit retry_safe=True and LOW static/dynamic risk; exceptions are not blindly retried. Step retries are capped at ten, with interruptible backoff inside the deadline. Workflow cancellation uses a fresh event per run so a new run cannot clear an older timed-out handler cancellation. Concurrent workflow starts are blocked.

Tests in test_phase1_reliability.py cover false results, malformed/None output, unverified success, legacy text without evidence, exceptions, partial completion, dependency blocking, safe retry exhaustion, cancellation and late completion. Existing state storage APIs and public method signatures remain. These tests use real managers/registry and synthetic handlers; they do not verify physical actions.
