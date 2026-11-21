# Security regression

Date: 2026-11-19. Decision: PARTIALLY ACCEPTED â€” Phase 1 is NOT complete; Phase 2 has NOT started.

Registry authorization still precedes execution. Denials return BLOCKED and never invoke the handler in the dedicated regression. Required permissions are now checked through the existing permission manager; revocation blocks the next dispatch. No RiskLevel downgrade or UAC bypass introduced. Raw tool arguments and exception messages are no longer logged by Tool.execute; the logging regression checks synthetic private values.

Existing SecurityManager tests, denied-action and permission-revocation tests executed. WhatsApp confirmation metadata is restored without changing force_send/confirm_call checks. The Chrome-close test supplies action-specific test authorization and a fake process boundary, retaining the HIGH-risk production gate. WhatsApp routing tests use a synthetic unavailable call transport; no call is made.

REST authorization configuration and direct executor paths were inspected but not comprehensively hardened/certified. Existing broad logging outside the changed dispatcher has not undergone complete secret-redaction certification. These are remaining audit limits, not grounds to claim full security acceptance.
