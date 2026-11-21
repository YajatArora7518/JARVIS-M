"""Render audit-only evidence; no application imports."""
import collections
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
rows=json.loads((ROOT/'PHASE02_TEST_EVIDENCE_FINAL.json').read_text(encoding='utf-8'))
total=collections.Counter()
lines=['# Phase 0.2 execution matrix','', 'All 82 files attempted in disposable copies. Final run only; initial harness run excluded to avoid double counting. Secret/config/memory JSON not copied. Existing assertions unchanged. Guards deny external IO; native dependencies may fail import. Blocked outcomes are not production failures. Counts exclude uncollected cases and partial timeout runs.','', '| File | Static definitions | Collected | Passed | Failed/unresolved | Guard blocked | Skipped | Exit | Seconds |','|---|---:|---:|---:|---:|---:|---:|---:|---:|']
for r in rows:
 e=r.get('evidence',{}); by=collections.defaultdict(list); c=collections.Counter()
 for p in e.get('reports',[]):by[p['nodeid']].append(p)
 for node,reps in by.items():
  failures=[p for p in reps if p['outcome']=='failed']
  if failures:c['blocked' if any('AUDIT_BLOCKED' in p['traceback'] for p in failures) else 'failed']+=1
  elif any(p['outcome']=='skipped' for p in reps):c['skipped']+=1
  elif any(p['when']=='call' and p['outcome']=='passed' for p in reps):c['passed']+=1
 c['collected']=len(e.get('collected',[]));total.update(c)
 total['collection_error_files']+=bool(e.get('collection_errors'));total['timeout_files']+=r.get('status')=='TIMEOUT'
 lines.append('| '+r['file']+' | '+ ' | '.join(str(v) for v in [r['static_tests'],c['collected'],c['passed'],c['failed'],c['blocked'],c['skipped'],r['exit_code'],r['seconds']])+' |')
lines+=['','## Consolidated final outcomes','',str(dict(total)),'','A setup/teardown guard failure counts once per node as blocked. A non-guard failure may still be secondary to isolation or missing fixture data, and must not be labeled a confirmed production defect. Unique attempted nodes are the sum of the four disjoint outcome categories. Total call-phase executions may be lower than collected because setup failed.','', '## Commands and tracebacks','', 'Parent: python -B tools/phase02_audit.py --final. Per-file child commands, exit codes, stdout/stderr, collected node IDs and exact failure tracebacks are in PHASE02_TEST_EVIDENCE_FINAL.json. One 25-second timeout has partial console output but no complete node ledger. No timeout is counted as passed.','', '## Static dependency/call inspection']
for r in rows:
 lines+=['', '### '+r['file'],'', 'Imports: '+', '.join(r['imports']), '', 'Calls inspected: '+', '.join(r['calls'])]
(ROOT/'PHASE02_TEST_MATRIX.md').write_text('\n'.join(lines),encoding='utf-8')
print(dict(total))
