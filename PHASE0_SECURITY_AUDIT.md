# Phase 0 security audit — 2026-11-17

## Phase 0.2 update — 2026-11-17

Audit children deny external network, process launch, native desktop/hardware imports and writes outside disposable copies. Python guards are not an OS security boundary. No physical acceptance performed. Proposed permission broker and sensitive-data policy are in PHASE02_PERSONAL_AI_ARCHITECTURE.md.
See PHASE02_FINAL_CLOSURE_REPORT.md and PHASE02_TEST_EVIDENCE_FINAL.json for current evidence and limitations. Earlier dated findings below remain historical.

Static findings, not penetration-test certification.

1. High/critical operations: validate_and_authorize selects maximum static/dynamic risk and denies without confirmation callback. Existing protected-system-path checks are string based; canonical paths/aliases require further review.
2. Tool.execute logs complete args and converts some unstructured output into verified success. Personal message bodies, paths or credentials supplied as arguments could enter logs. Recommend structured redaction and evidence-aware verification in approved Phase 1.
3. check_permission only raises when callback is absent; it does not itself call the callback. Audit callers before relying on it as an authorization gate.
4. REST API key check only rejects when a key is configured. Default host is loopback; configurable non-loopback hosting without a key needs a fail-closed gate. CORS is not authentication.
5. Workflow and macro status can mark a failed ToolResult complete because code checks exceptions rather than result.success.
6. Browser search refuses absent CDP inside its coroutine, but engine starts its worker before that check. It shadows the caller engine name with automation object. No live browser was attached by this audit.
7. Existing fetch protections must continue to validate each redirect; no protection removed.
8. Existing tests include whatsapp_send_message(... force_send=True). Broad suite must be isolated before execution; testing does not authorize sending messages.

No keys, private configuration values, cookies, message content, or stored memory were printed. No dependencies installed or security controls changed. Edge integration and OCR installation remain DEFERRED.


## Phase 0.1 evidence addendum — 2026-11-17

Phase 0.1 safety finding: unmocked command-pipeline tests have no fixture preventing close_app, volume or calls. source=test does not enforce dry-run. Do not rerun them on the user's desktop. Guarded pure tests denied file writes, process launch, sockets, native library loading and file mutations. Guards are not an OS sandbox and were not used to certify arbitrary native automation modules.

