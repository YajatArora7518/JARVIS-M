"""Render evidence-based Phase 1 reports; never imports application modules."""
import ast
import collections
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
labels=sys.argv[1:]
if len(labels)!=2:
    raise SystemExit('Supply the two final complete tests/ run labels')
runs=[json.loads((ROOT/f'PHASE1_RUN_{label}.json').read_text(encoding='utf-8')) for label in labels]
if any(not run.get('evidence',{}).get('completed') or run.get('timeout') for run in runs):
    raise SystemExit('Final report requires two completed test runs; incomplete evidence must remain diagnostic')


def outcomes(run):
    groups=collections.defaultdict(list)
    for report in run.get('evidence',{}).get('reports',[]): groups[report['nodeid']].append(report)
    result={}
    for node,reports in groups.items():
        bad=[p for p in reports if p['outcome']=='failed']
        if bad:
            trace='\n'.join(p['traceback'] for p in bad)
            status='blocked' if any(marker in trace for marker in ['PHASE1_EXTERNAL_BOUNDARY','PHASE1_ADAPTER_UNCONFIGURED']) else 'failed'
        elif any(p['outcome']=='skipped' for p in reports): status,trace='skipped',''
        elif any(p['when']=='call' and p['outcome']=='passed' for p in reports): status,trace='passed',''
        else: status,trace='incomplete',''
        result[node]={'status':status,'traceback':trace}
    return result


states=[outcomes(r) for r in runs]
latest=states[-1]
counts=[collections.Counter(v['status'] for v in state.values()) for state in states]
baseline=json.loads((ROOT/'PHASE1_SOURCE_BASELINE.json').read_text(encoding='utf-8'))
changed=[name for name,digest in baseline.items() if (ROOT/name).exists() and hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]
new=['core/execution_control.py','tests/test_phase1_reliability.py','tests/test_phase1_registry.py','tools/phase1_register.py','tools/phase1_test_runner.py','tools/phase1_test_adapters.py','tools/phase1_desktop_fixture.py','tools/phase1_reports.py','tools/phase1_closure_fixtures.py','tests/test_phase1_continuation.py']
source_list='\n'.join('- '+name for name in sorted(set(changed+new)))
source_list+='\n\nLegacy smoke tests returning (False, detail) previously counted as passed under pytest. The conftest hook now asserts the original tuple outcome. This exposed SDK source-fetch and shortcut-fixture failures: UTF-8 HTTP response metadata and packaged icon assets supply the missing external prerequisites. Actual source/citation verification and shortcut generation still execute. Earlier green runs before this correction are diagnostic only.'
date='2026-11-19'
decision='PARTIALLY ACCEPTED â€” Phase 1 is NOT complete; Phase 2 has NOT started.'
common=f'Date: {date}. Decision: {decision}\n\n'


def write(name,title,body):
    (ROOT/name).write_text('# '+title+'\n\n'+common+body+'\n',encoding='utf-8')


run_lines=['| Run | Collected | Passed | Failed | Guard/adapter blocked | Skipped | Collection errors | Timeout | Exit | Seconds |','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
for label,run,count in zip(labels,runs,counts):
    e=run.get('evidence',{})
    run_lines.append('| '+label+' | '+' | '.join(map(str,[len(e.get('collected',[])),count['passed'],count['failed'],count['blocked'],count['skipped'],len(e.get('collection_errors',[])),int(run.get('timeout',False)),run['exit_code'],round(run['seconds'],3)]))+' |')
table='\n'.join(run_lines)
table+='\n\nOwned-process cleanup observations: '+json.dumps({label:run.get('cleanup_errors',[]) for label,run in zip(labels,runs)})+'. Warnings are retained in the raw run stdout; passing tests do not imply warning-free or live acceptance.'
differences=sorted(n for n in set(states[0])|set(states[1]) if states[0].get(n,{}).get('status')!=states[1].get(n,{}).get('status'))
results=table+f'\n\nUnique nodes in the final run: {len(latest)}. Repeat runs are NOT added together. Outcome differences across these runs: {len(differences)}. Original baseline is 82 files; the tests directory now contains {len(list((ROOT/"tests").rglob("test_*.py")))} files including the Phase 1 regression modules. All original files remain. Pytest reports failed+blocked as failures; this table separates explicit boundary failures.\n\n'
results+='Commands: '+ '; '.join(f'`python -B tools/phase1_test_runner.py {label}`' for label in labels)+'. Child pytest arguments and Python version are recorded in each PHASE1_RUN_<label>.json. All tests/ nodes are selected, no -k, deselection, new skip or xfail. This is the complete tests/ suite, NOT successful repository-root acceptance.\n\n'
results+='Repository-root collection/execution was also attempted without excluding test paths. See PHASE1_RUN_root_collection*.json and PHASE1_RUN_root_full*.json. Scratch/script import-time exits and stream replacement prevent clean root collection. The initial UI smoke import was made import-safe; other script problems remain. No root run is called passing.\n\n'
for root_path in sorted([*ROOT.glob('PHASE1_RUN_root_full*.json'), *ROOT.glob('PHASE1_RUN_continuation_root.json'), *ROOT.glob('PHASE1_RUN_continuation_collection.json')]):
    root_run=json.loads(root_path.read_text(encoding='utf-8'))
    results+=f"Root attempt {root_path.name}: exit {root_run['exit_code']}, timeout {root_run.get('timeout',False)}, elapsed {root_run['seconds']:.3f}s; targets {root_run.get('targets',[])}. Import-time scripts attempted guarded external operations and the no-progress watchdog ended the run. These attempts do not establish successful collection or full execution.\n\n"
results+='Environment: Windows, installed Python runtime/dependencies (exact version in JSON), sanitized credentials/home/appdata/temp, disposable source and curated asset copies, synthetic contacts/profile/timetable. Existing source dependencies reused, no packages installed. External sockets/processes/desktop actions guarded; owned local test servers and exact Playwright driver allowed. Installed bundled Chromium uses fresh headless profiles, existing CDP attachment is disabled. Camera/audio/windows boundaries simulated; selected desktop integration modules use the stateful phase1_desktop_fixture.py process/window emulator. Native installation discovery is not certified by that emulator. No physical device/account acceptance. Python guards are not an OS security sandbox.\n\n'
results+='Full tracebacks, per-phase node reports and durations are in the corresponding JSON evidence. CLI-style boolean/detail smoke tests now have their returned result asserted by pytest; the former ignored-False false-pass mechanism is closed. Earlier continuation_full1/full2 runs predate this enforcement and are diagnostic, not final acceptance. Historical/diagnostic runs are not summed.\n\n'
results+='## Per-file final outcomes\n\n| File | Passed | Failed | Blocked | Skipped |\n|---|---:|---:|---:|---:|\n'
files=collections.defaultdict(collections.Counter)
for node,data in latest.items(): files[node.split('::')[0]][data['status']]+=1
for file,c in sorted(files.items()): results+='| '+file+' | '+' | '.join(str(c[k]) for k in ['passed','failed','blocked','skipped'])+' |\n'
write('PHASE1_FULL_TEST_RESULTS.md','Phase 1 complete automated test evidence',results)
write('PHASE1_TEST_RESULTS.md','Phase 1 test results',table+'\n\nSee PHASE1_FULL_TEST_RESULTS.md for commands, environment, per-file counts and repository-root limitations. See PHASE1_RUN_core_final2.json for the separately executed 194-pass focused run; it overlaps the complete suite and is not added to unique counts.')

implementation='## Implemented changes\n\nFailed or unverified registry results stop workflow/macro dependencies. Results retain legacy fields and add status/failure_status/failed_step. Tool deadlines use bounded worker capacity and explicit cancellation semantics. Browser engine forwarding, provider URL bases/labels and supported selectors are corrected. Voice-call serialization adds the legacy intent plus canonical_intent. Missing WhatsApp confirmation status/verified fields are restored without granting permission. Two routing cases (Google Chrome and normalized screen observation) are fixed. Explicit WhatsApp connective grammar is parsed before generic social parsing.\n\n'
implementation+='No registered tools removed or renamed. No production Gemini Live, HUD, TTS, STT, personal memory expansion or continuous monitoring implementation. Public signatures retained; ToolResult.status is appended and serialized as an additive field. Legacy Discord placeholder completions now delegate to the existing verified provider; ambiguity and call-confirmation checks remain. Legacy text-handler invocation success remains compatible, but text alone is no longer verified completion for workflows. Eight outstanding synchronous workers is a new bounded-capacity limit; saturation is BLOCKED, not queued indefinitely.\n\n'
implementation+='## Exact Python files changed/added this phase\n\n'+source_list+'\n\nThe source hash snapshot distinguishes this phase from pre-existing user edits. Existing HEAD was b2b8af1bb18303208574928df72952b349369e73. No reset/clean/stash/revert used. Historical Phase 0 evidence preserved.\n\n'
implementation+='## Continuation fixes\n\nNamed parameters now bind correctly through variadic lazy wrappers; handlers are still invoked once. Comma-separated app requests preserve every target and stop after an unverified step. Ollama invalidation clears health and model caches. Discord verified controls retain legacy state fields. Known web-registry destinations participate in app fallback, and Chrome requests use a valid HTTPS startup URL. Existing email/calendar read providers are reachable through explicit intents, with permission/privacy checks and bounded waiting; browser login alone is never treated as content evidence. The dashboard child uses the same external guards as its parent; cleanup errors are retained separately.\n\n'
implementation+='## Review and limits\n\nGraphify report inspected but stale (commit 31034ce6); current callers were traced directly. Production changes reviewed with git diff; git diff --check result is recorded in PHASE1_FINAL_ACCEPTANCE_REPORT.md. The user explicitly approved correcting 62 to 73 and documented obsolete expectations. The corrected inventory test checks count, uniqueness and callable handlers. UI-submission evidence is distinguished from delivery; no assertion correction grants an unavailable capability. New fixture setup supplies external prerequisites rather than changing expected outcomes. Full semantic schema/risk-path certification and all failure root causes are not closed.\n'
write('PHASE1_IMPLEMENTATION_REPORT.md','Phase 1 implementation',implementation)

write('PHASE1_WORKFLOW_RELIABILITY_REPORT.md','Workflow and macro reliability','Before: run_macro marked any registry return COMPLETED; run_workflow set success=True without inspecting the result. After: strict result_status classification blocks downstream work on FAILED, UNKNOWN, BLOCKED, CANCELLED or TIMED_OUT, preserving completed steps and exact failed_step. Partial work is PARTIALLY_COMPLETED with a separate failure_status. Empty sequences remain successful no-ops.\n\nRetries require explicit retry_safe=True and LOW static/dynamic risk; exceptions are not blindly retried. Step retries are capped at ten, with interruptible backoff inside the deadline. Workflow cancellation uses a fresh event per run so a new run cannot clear an older timed-out handler cancellation. Concurrent workflow starts are blocked.\n\nTests in test_phase1_reliability.py cover false results, malformed/None output, unverified success, legacy text without evidence, exceptions, partial completion, dependency blocking, safe retry exhaustion, cancellation and late completion. Existing state storage APIs and public method signatures remain. These tests use real managers/registry and synthetic handlers; they do not verify physical actions.')

write('PHASE1_TIMEOUT_AND_CANCELLATION_REPORT.md','Timeout and cancellation','Tool.execute and post-verification respect the configured deadline; workflow steps pass their remaining timeout without changing the registered tool timeout. Nested dispatch inherits the enclosing deadline. Async handlers are awaited and their asyncio timeout/cancellation becomes an explicit result.\n\nSynchronous handlers run in daemon worker threads with eight global slots and no unbounded queue. A timeout bounds the caller wait; it DOES NOT kill the running synchronous function. execution_may_continue=True communicates this. The slot remains occupied until that worker exits; repeated hung handlers saturate and block further work. Context-local cooperative cancellation is available via execution_cancelled(); workflows/macros check it before dependencies. No hard-cancellation claim is made.\n\nThe old optimization-module timeout was caused in the guarded environment by event-loop wakeup socket creation being blocked, delaying browser initialization. The test-only socketpair exception permits the standard-library wakeup channel while external connections remain blocked. The module then completed; its remaining mocked browser test required an explicit CDP-present fixture and async element.evaluate. The complete affected module passed in PHASE1_RUN_contracts1.json.\n\nPhysical thread-affine COM/GUI handlers and indefinitely blocked native code remain live-acceptance risks. No baseline physical latency benchmark was available; no claim of zero physical latency regression. Latest synthetic measurement: '+json.dumps(runs[-1].get('performance',{}))+'. Allocated memory growth includes test/logging allocations, not a proven production leak rate.')

write('PHASE1_BROWSER_SEARCH_FIX_REPORT.md','Browser search fix','Root cause: search_in_browser imported browser_automation_engine as engine, replacing the caller engine identifier. It now uses automation and forwards engine unchanged. Relative links resolve against the selected search URL; labels derive from the provider host. Existing Google redirect handling retained. Selectors include existing engines and YouTube video headings. Existing search preferences and provider credentials were not replaced.\n\nMocked URL/label tests cover Google, Bing, DuckDuckGo, Brave, Yahoo and YouTube; global and explicit preferences, invalid engines, missing CDP and forwarding are exercised. The browser path uses allow_launch=False. Live search-provider HTML/API availability is NOT verified. Real headless DOM tests run against fixture pages in fresh bundled Chromium profiles; user Chrome sessions are not used.')

registry=runs[-1].get('registry',{})
write('PHASE1_REGISTRY_REPORT.md','Tool registry verification',f'Guarded tests recorded {len(registry)} registry entries. Expected count: 73; zero duplicate public names. All lazy targets and inline wrapper import targets were imported without invoking consequential handlers. Handler signatures and required-property membership were checked. The former file_controller, youtube_video and visual_agent import blocks are addressed by library initialization and external-boundary adapters. Full rows/signatures/schema/risk values are in the final run JSON registry field.\n\nThis verifies target resolution and structural schemas, not every argument combination, every wrapper branch or all physical behavior. The user subsequently approved correcting the old 62-tool assertion to 73. test_tool_registry_preserves_73_tools now also checks unique names and callable handlers; the independent registry module resolves all handler targets.')

write('PHASE1_SECURITY_REGRESSION_REPORT.md','Security regression','Registry authorization still precedes execution. Denials return BLOCKED and never invoke the handler in the dedicated regression. Required permissions are now checked through the existing permission manager; revocation blocks the next dispatch. No RiskLevel downgrade or UAC bypass introduced. Raw tool arguments and exception messages are no longer logged by Tool.execute; the logging regression checks synthetic private values.\n\nExisting SecurityManager tests, denied-action and permission-revocation tests executed. WhatsApp confirmation metadata is restored without changing force_send/confirm_call checks. The Chrome-close test supplies action-specific test authorization and a fake process boundary, retaining the HIGH-risk production gate. WhatsApp routing tests use a synthetic unavailable call transport; no call is made.\n\nREST authorization configuration and direct executor paths were inspected but not comprehensively hardened/certified. Existing broad logging outside the changed dispatcher has not undergone complete secret-redaction certification. These are remaining audit limits, not grounds to claim full security acceptance.')

write('PHASE1_FEATURE_PARITY_REPORT.md','Feature parity',results+'\n## Scope of verification\n\nVERIFIED AUTOMATED: new core regression tests and passing existing nodes. VERIFIED INTEGRATION: isolated real DOM/local-server and routing/registry tests where their final nodes pass. VERIFIED LIVE: none for accounts, hardware or AI providers. PARTIALLY VERIFIED: overall application parity because repository-root collection/execution remains incomplete. The approved obsolete-contract conflicts are resolved; live account/device acceptance remains separate. No removed feature/tool is used to manufacture passing results. No production personal-memory, camera-continuous, screen-continuous, mood, OCR, Edge or HUD expansion was started.')

# Preserve every old adverse outcome, including collection errors and the timeout.
old=json.loads((ROOT/'PHASE02_TEST_EVIDENCE_FINAL.json').read_text(encoding='utf-8'))
retests=[]
for row in old:
    adverse={p['nodeid']:p['traceback'] for p in row.get('evidence',{}).get('reports',[]) if p['outcome']=='failed'}
    for node,trace in adverse.items():
        current=latest.get(node.replace('test_tool_registry_preserves_62_tools','test_tool_registry_preserves_73_tools'),{'status':'not_collected','traceback':''})
        cause='external-boundary isolation' if 'AUDIT_BLOCKED' in trace else 'requires individual causal review'
        retests.append({'file':row['file'],'nodeid':node,'original_error':trace,'classification':cause,'status':current['status'],'latest_traceback':current['traceback'],'correction':'test-only isolation and reviewed production fixes; passing retest is not proof of a unique original root cause','evidence':f'PHASE1_RUN_{labels[-1]}.json'})
    for i,trace in enumerate(row.get('evidence',{}).get('collection_errors',[])):
        retests.append({'file':row['file'],'nodeid':row['file']+'::COLLECTION_'+str(i),'original_error':trace,'status':'collection_resolved' if row['file'] in files else 'unresolved','classification':'native/import isolation','retest_counts':dict(files.get(row['file'],{}))})
    if row.get('status')=='TIMEOUT':
        retests.append({'file':row['file'],'nodeid':row['file']+'::TIMEOUT','original_error':row.get('stdout',''),'status':'module_completed' if row['file'] in files else 'unresolved','classification':'event-loop wakeup isolation; browser fixture prerequisites','retest_counts':dict(files.get(row['file'],{}))})
(ROOT/'PHASE1_REMEDIATION_RETESTS.json').write_text(json.dumps(retests,indent=2),encoding='utf-8')
register=ROOT/'PHASE1_TEST_FAILURE_REMEDIATION_REGISTER.md'
history=register.read_text(encoding='utf-8').split('\n# Phase 1 retest disposition')[0]
update='\n# Phase 1 retest disposition\n\nThis section supersedes original OPEN markers above; original traces/assertions are retained as history. A passing retest is distinguished from a fully established causal resolution. Every original adverse node/collection error/timeout has a mapping in PHASE1_REMEDIATION_RETESTS.json.\n\n| Original node/event | Latest disposition |\n|---|---|\n'
for item in retests: update+='| '+item['nodeid'].replace('|','\\|')+' | '+item['status']+' |\n'
update+='\n## Remaining current failures\n\nThe following failures remain open; assertions were not weakened. Each exact trace below is retained. The 62/73 contradiction was subsequently corrected with explicit user approval. Missing synthetic prerequisites and obsolete mocks require further work; no blanket production-bug classification is made.\n'
for node,data in latest.items():
    if data['status'] in {'failed','blocked'}:
        update+='\n### '+node+'\n\nStatus: OPEN ('+data['status']+'). Proposed correction: inspect the exact assertion/transport fixture against the current supported contract; preserve valid assertions and security requirements. Retest: failing in '+labels[-1]+'.\n\n```text\n'+data['traceback']+'\n```\n'
register.write_text(history+update,encoding='utf-8')

write('PHASE1_FINAL_ACCEPTANCE_REPORT.md','Phase 1 final acceptance',table+'\n\n'+decision+'\n\nCore fixes have automated evidence, but the all-tests-pass gate is NOT met. Repository-root script collection/execution and physical acceptance limitations remain; exact tests-directory outcomes are shown above. The earlier 62/73 assertion conflict is resolved through explicit user approval; it is no longer an acceptance blocker.\n\nNo tests deleted or new skip/xfail added. Approved obsolete-contract assertions were corrected while retaining failure, permission, recipient and verification checks. No real message/call, microphone/camera activation, user-app closing or user-profile browser control used for acceptance. The runner attempts cleanup of owned descendants and temporary profiles. Any cleanup_errors in raw evidence are unresolved cleanup observations, not successful disposal claims.\n\nRequired reports and full raw evidence are present. See PHASE1_IMPLEMENTATION_REPORT.md for exact files. Git diff review completed; git diff --check passed (exit 0). No Phase 2 work. Remaining work is explicitly open, not silently accepted.')
print(table)
print('Old adverse mappings:',len(retests),'Outcome differences:',differences)

# Preserve the last complete pre-continuation failure set and its exact traces.
prior=outcomes(json.loads((ROOT/'PHASE1_RUN_full7.json').read_text(encoding='utf-8')))
causes={
 'test_addressing.py':'Missing Hinglish read pattern; addressing test consumed obsolete string schema instead of structured message.',
 'test_android_whatsapp_and_system_fixes.py':'Old unavailable-provider string and power-executed expectations conflicted with explicit errors and accepted-but-unverified power request.',
 'test_app_first_whatsapp_routing.py':'Retired launcher mocks did not supply native observations; implicit WhatsApp web fallback is now explicit; Chrome startup used a disallowed about:blank URL.',
 'test_app_registry.py':'Registry/PATH tests mocked retired helpers and suppressed the process fixture; actual registry boundary and process/window observations now supplied. Unknown app has no invented web fallback.',
 'test_daily_use_readiness.py':'Obsolete primary key and generic intent names; missing explicit account-read routing restored through existing permission-checked providers.',
 'test_final_integration.py':'Obsolete primary key and generic intent names; missing explicit account-read routing restored.',
 'test_dashboard_acceptance.py':'Child launch was guarded; exact guarded dashboard subprocess now allowed and actual WebChannel remains tested.',
 'test_runtime_routing_fixes.py':'Missing screen pixel/OCR/JSON-response fixtures, stale confidence assumption, missing native window evidence; count corrected with user approval.',
 'test_universal_app_launcher.py':'Unknown middle app was dropped; explicit list now executes in order and stops before Calculator. Packaged-app launch represented at OS boundary.',
 'test_universal_control.py':'Missing signed-in DOM fixtures, stale result fields/statuses, shared Ollama health cache, and missing important-contact fixture. Actual control transitions and submission evidence tested.',
 'test_universal_desktop_control.py':'Missing process/window/registry observations in isolated OS environment.',
 'test_universal_social_automation.py':'No synthetic ambiguous contact directory; installed browser does not prove authenticated SEND capability; text target cannot prove video playback.',
 'test_web_automation.py':'Current discrete tool name and installed-desktop unavailable contract replaced legacy implicit browser fallback expectation.',
 'test_web_first_master.py':'Explicit WhatsApp Web and YouTube-specific route supersede old generic routing. Known web-registry destinations were missing from app fallback.',
 'test_whatsapp_delivery.py':'Desktop send path reports DESKTOP_UNAVAILABLE, not legacy CDP_UNAVAILABLE. False success/verification checks preserved.',
 'test_whatsapp_full_action_automation.py':'Named query lost inside variadic lazy wrapper. Real native-WebView DOM selection now tested through dispatcher.',
 'test_whatsapp_upgrade.py':'Old string-return/mock target was retired; actual installed executor and sent-tick evidence now tested. Desktop fallback contract corrected.',
 'test_windows_whatsapp_desktop.py':'Keystroke-only fixtures could not prove message/call completion; real isolated DOM supplies observations, exact ambiguous contacts supplied, no-control failure checks retained.',
}
rows=[]
for node,data in prior.items():
    if data['status'] not in {'failed','blocked'}: continue
    current_node=node.replace('test_tool_registry_preserves_62_tools','test_tool_registry_preserves_73_tools')
    rows.append({'nodeid':node,'current_nodeid':current_node,'original_traceback':data['traceback'],
                 'root_cause':causes.get(node.split('::')[0].split('/')[-1],'Individual review remains open'),
                 'latest':latest.get(current_node,{'status':'not_collected'}),'evidence':f'PHASE1_RUN_{labels[-1]}.json'})
(ROOT/'PHASE1_CONTINUATION_REMEDIATION.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
with register.open('a',encoding='utf-8') as f:
    f.write('\n## Continuation: every prior failed/blocked node\n\nOriginal exact traces, current node mappings and dispositions: PHASE1_CONTINUATION_REMEDIATION.json. Passing means executed, not merely absent from collection.\n\n| Node | Cause/correction | Latest |\n|---|---|---|\n')
    for row in rows:f.write('| '+row['nodeid']+' | '+row['root_cause']+' | '+row['latest']['status']+' |\n')
inventory=json.loads((ROOT/'PHASE1_CONTINUATION_SOURCE_CHECK.json').read_text(encoding='utf-8'))
coverage='\n## All discovered test files\n\nFiles without completed pytest nodes below are NOT counted as passed. Repository-root import-time manual scripts remain an acceptance gap. Compilation is separate from execution.\n\n| File | Final tests/ execution |\n|---|---|\n'
for file in inventory['test_files']:
    key=file.replace('\\','/')
    coverage+='| '+key+' | '+(json.dumps(dict(files[key])) if key in files else 'NOT COMPLETED by root discovery/execution')+' |\n'
for name in ['PHASE1_FULL_TEST_RESULTS.md','PHASE1_FEATURE_PARITY_REPORT.md']:
    with (ROOT/name).open('a',encoding='utf-8') as f:f.write(coverage)
