"""Test-only disposable audit runner; never imports production code in the parent."""
import ast
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]

def child(target):
    sys.path.insert(0, str(Path.cwd()))
    import importlib.abc
    import logging
    import pytest
    sys.dont_write_bytecode = True
    base = Path.cwd().resolve()
    allowed = [base, Path(sys.base_prefix).resolve()]
    def within(path, roots):
        try:
            p = Path(path).resolve()
            return any(p.is_relative_to(r) for r in roots)
        except (TypeError, ValueError, OSError):
            return isinstance(path, int)
    class BlockNative(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            root = fullname.split('.')[0]
            if root.startswith('win32') or root in {'pyautogui','pywinauto','comtypes','pythoncom','winreg','sounddevice','pyaudio','cv2','mss','pyperclip','pygetwindow'}:
                raise ImportError('AUDIT_BLOCKED_NATIVE:' + root)
    sys.meta_path.insert(0, BlockNative())
    def guard(event, args):
        if event in {'socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system','os.startfile','os.startfile/2','ctypes.dlopen','ctypes.dlsym','winreg.OpenKey'}:
            raise PermissionError('AUDIT_BLOCKED:' + event)
        if event == 'open':
            path, mode, flags = args
            write = isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)
            if not within(path, [base] if write else allowed):
                raise PermissionError('AUDIT_BLOCKED:file_access')
        if event in {'os.remove','os.rmdir','os.mkdir','os.chmod','os.listdir','os.scandir'} and not within(args[0], allowed if event in {'os.listdir','os.scandir'} else [base]):
            raise PermissionError('AUDIT_BLOCKED:filesystem')
        if event in {'os.rename','os.link','os.symlink'} and not all(within(p,[base]) for p in args[:2]):
            raise PermissionError('AUDIT_BLOCKED:filesystem')
    sys.addaudithook(guard)
    if target.endswith('phase02_registry_probe.py'):
        import runpy
        runpy.run_path(target, run_name='__main__')
        return 0
    class Evidence:
        def __init__(self): self.items=[]; self.results=[]; self.errors=[]
        def pytest_collection_finish(self, session): self.items=[i.nodeid for i in session.items]
        def pytest_collectreport(self, report):
            if report.failed: self.errors.append(str(report.longrepr))
        def pytest_runtest_logreport(self, report):
            self.results.append({'nodeid':report.nodeid,'when':report.when,'outcome':report.outcome,'duration':report.duration,'traceback':str(report.longrepr) if report.failed else ''})
    e=Evidence()
    rc=pytest.main(['-q','--capture=sys','-p','no:cacheprovider','-p','no:logging',target], plugins=[e])
    print('AUDIT_JSON:'+json.dumps({'collected':e.items,'reports':e.results,'collection_errors':e.errors}))
    return int(rc)

def main():
    output=ROOT/('PHASE02_REGISTRY_EVIDENCE.json' if '--registry' in sys.argv else 'PHASE02_TEST_EVIDENCE_FINAL.json' if '--final' in sys.argv else 'PHASE02_TEST_EVIDENCE.json')
    if output.exists(): raise RuntimeError('Evidence already exists; refusing overwrite')
    files=sorted(ROOT.glob('tests/**/test_*.py'))
    if '--registry' in sys.argv: files=[ROOT/'tools/phase02_registry_probe.py']
    sources=[]
    for p in ROOT.rglob('*'):
        rel=p.relative_to(ROOT)
        if any(part in {'.git','BACKUPS','__pycache__','.venv','venv','node_modules','graphify-out','.agents'} for part in rel.parts): continue
        if p.is_file() and (p.suffix=='.py' or rel.parts[0]=='assets' and p.suffix in {'.html','.js','.css'}): sources.append(p)
    def run(p):
        tree=ast.parse(p.read_text(encoding='utf-8-sig'))
        imports=sorted({n.module or '' for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)}|{a.name for n in ast.walk(tree) if isinstance(n,ast.Import) for a in n.names})
        record={'file':p.relative_to(ROOT).as_posix(),'static_tests':sum(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name.startswith('test_') for n in ast.walk(tree)), 'imports':imports,'calls':sorted({ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n,ast.Call)})}
        with tempfile.TemporaryDirectory(prefix='jarvis_phase02_') as tmp:
            base=Path(tmp)
            for src in sources:
                dest=base/src.relative_to(ROOT); dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dest)
            for directory in ['config','memory','data','logs','temp']: (base/directory).mkdir(exist_ok=True)
            env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','PATH','PATHEXT','COMSPEC'}}
            env.update(TEMP=tmp,TMP=tmp,USERPROFILE=tmp,APPDATA=tmp,LOCALAPPDATA=tmp,PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHONDONTWRITEBYTECODE='1',QT_QPA_PLATFORM='offscreen')
            command=[sys.executable,'-B',str(base/'tools/phase02_audit.py'),'--child',record['file']]
            start=time.monotonic()
            try:
                r=subprocess.run(command,cwd=base,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=25)
                record.update(exit_code=r.returncode,stdout=r.stdout,stderr=r.stderr)
                if 'AUDIT_JSON:' in r.stdout:
                    plain,data=r.stdout.rsplit('AUDIT_JSON:',1); record['stdout']=plain;record['evidence']=json.loads(data.strip())
            except subprocess.TimeoutExpired as ex:
                record.update(exit_code=None,status='TIMEOUT',stdout=str(ex.stdout or ''),stderr=str(ex.stderr or ''))
            record['seconds']=round(time.monotonic()-start,3)
            record['command']='python -B tools/phase02_audit.py --child '+record['file']
        print(record['file'],record['exit_code'],record['seconds'],flush=True)
        return record
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(run,files))
    output.write_text(json.dumps(results,indent=2),encoding='utf-8')
    print('EVIDENCE',output,flush=True)

if __name__=='__main__':
    if '--child' in sys.argv: raise SystemExit(child(sys.argv[-1]))
    main()
