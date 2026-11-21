# College Intelligence — approved scope

Date: 2026-11-19 (Asia/Calcutta).

The user requested this feature in addition to the ongoing Phase 1 remediation.
Provider selection: Google Workspace / Gmail. Urgent calling preference:
opt-in automatic calls to the user's configured number. Neither account access
nor calling is active. Core reliability remains the current implementation task.

Reuse `actions/college_mode.py`, `actions/college_schedule.py`, the existing
permission manager, notification engine, task/reminder storage, production TTS
queue and HUD bridge. Preserve existing tools and public schemas. Locate any
actual sponsorship-alert implementation before replacing it; do not assume the
quoted proposal was implemented.

## Required behavior

- User-initiated OAuth authorization for the selected college Gmail account;
  least-privilege read access, no stored account password. Protect refresh tokens
  with the existing Windows secure-storage mechanism, after inspection.
- Opt-in monitored senders/domains and course/semester configuration. Fetch new
  messages within bounded limits; retain source message IDs and provenance.
- Identify academic notices, registration/exam/quiz/practical changes, class and
  room changes, assignment deadlines, and notes/PDF/PPT attachments. Suppress
  promotions and unrelated invitations; uncertain classifications remain review
  items rather than urgent calls.
- Resolve dates using the notice timestamp and configured timezone. Ambiguous
  dates, relative weekday ambiguity and conflicting notices require review.
  Never silently overwrite the verified timetable with an uncertain extraction.
- Deduplicate notices and updates. Maintain acknowledgement, quiet hours,
  cooldowns, bounded retries, monitoring-gap status and graceful shutdown.
- Daily briefing includes verified classes, due assignments and important notices.
  Subject-wise attachment organization must sanitize filenames, limit sizes and
  avoid executing files. Do not download unrelated attachments automatically.
- Calendar insertion requires explicit approval; read/write OAuth permissions
  remain separate. Email delete, forward and reply require separate approval.
- Existing JARVIS TTS/dashboard alerts remain available independently of calling.
  Automatic urgent calls require a configured provider, verified destination,
  explicit opt-in and strict severity/duplicate/cooldown gates. No unbounded
  retries, calls to third parties, or claims of delivery without provider evidence.
- Provide status, connect/disconnect, pause, revoke credentials, account removal,
  review extracted updates, and inspect/delete stored college history controls.

## Validation and activation

Test OAuth error/revocation handling, missing configuration, pagination, rate
limits, malformed mail, date parsing, spam suppression, duplicates, schedule
conflicts, attachment path safety, permission checks, reminder persistence,
TTS privacy, call gating and shutdown using synthetic notices and transport
fixtures. Exercise existing routing, registry, voice, college and HUD regressions.
Mocked mail and phone responses are automated evidence, never live acceptance.

Pending configuration: OAuth application details/admin policy, authorized college
address, trusted senders/domains, semester/course mapping, timezone/briefing time,
calling provider and the user's verified destination number. Do not request or
record passwords or secret keys in chat.

## Inspected integration points

`actions/contact_directory.py` already implements desktop OAuth with a loopback
callback, state/PKCE and Windows account-bound encrypted token storage. Reuse
that established approach with separate Gmail scopes and token files; never
reuse the Contacts grant as mailbox authorization. The current email awareness
provider uses IMAP and browser sign-in checks, which are not a Gmail OAuth mail
reader. `actions/college_mode.py` already supplies timetable, assignments and
study helpers; extend its existing tool instead of replacing the 73-tool registry.

The inspected notification engine contains promotional-message suppression;
that is not evidence of a standalone sponsorship-alert feature to remove.

Status: PLANNED; not implemented or activated. Core Phase 1 repository-root
acceptance remains open. HIBP/cybersecurity remains deferred.
