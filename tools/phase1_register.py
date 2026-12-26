"""Preserve every Phase 0.2 adverse outcome before remediation."""
import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
rows = json.loads((ROOT / 'PHASE02_TEST_EVIDENCE_FINAL.json').read_text(encoding='utf-8'))
lines = ['# Phase 1 failure remediation register', '', 'Initial evidence preserved verbatim. Pending means not resolved; guard failures are not assumed production bugs. Updates must cite retest evidence. Original assertions remain unchanged.', '']
for row in rows:
    failures = {}
    for report in row.get('evidence', {}).get('reports', []):
        if report['outcome'] == 'failed':
            failures.setdefault(report['nodeid'], []).append(report['traceback'])
    for i, error in enumerate(row.get('evidence', {}).get('collection_errors', [])):
        failures[row['file'] + '::COLLECTION_' + str(i)] = [error]
    if row.get('status') == 'TIMEOUT':
        failures[row['file'] + '::TIMEOUT'] = [row.get('stdout', '') + row.get('stderr', '')]
    if not failures:
        continue
    tree = ast.parse((ROOT / row['file']).read_text(encoding='utf-8-sig'))
    for node, traces in failures.items():
        name = node.split('::')[-1].split('[')[0]
        fn = next((n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name), None)
        assertions = [ast.unparse(n) for n in ast.walk(fn) if isinstance(n, ast.Assert) or isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr.startswith('assert')] if fn else []
        text = '\n'.join(traces)
        category = 'isolation issue' if 'AUDIT_BLOCKED' in text else 'unclassified pending investigation'
        lines += ['## ' + node, '', 'File: ' + row['file'], '', 'Original assertion(s):', '```python', '\n'.join(assertions) or '(collection/timeout or no direct assertion)', '```', '', 'Actual error:', '```text', text, '```', '', 'Root cause: pending investigation; classification: ' + category + '.', 'Proposed correction: reproduce with an external-boundary adapter, preserve production logic and valid assertions, then fix verified cause.', 'Implementation status: OPEN. Retest result: pending.', '']
out = ROOT / 'PHASE1_TEST_FAILURE_REMEDIATION_REGISTER.md'
if out.exists():
    raise RuntimeError('Refusing to replace existing remediation history')
out.write_text('\n'.join(lines), encoding='utf-8')
snapshot = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in ROOT.rglob('*.py') if not any(part in {'.git','.venv','venv','BACKUPS','__pycache__','node_modules'} for part in p.relative_to(ROOT).parts)}
(ROOT / 'PHASE1_SOURCE_BASELINE.json').write_text(json.dumps(snapshot, indent=2), encoding='utf-8')
print('Remediation register created; source hashes captured:', len(snapshot))
