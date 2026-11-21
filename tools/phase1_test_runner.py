"""Run pytest in a disposable copy; external operations remain guarded."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def child(targets):
    sys.path.insert(0, str(Path.cwd()))
    import ctypes
    import ctypes.wintypes
    import asyncio
    import socket
    import threading
    import pytest
    import colorama.win32
    import click
    # Load runtime libraries before native-call guard installation, without devices.
    import numpy
    import PIL.Image
    from tools.phase1_test_adapters import install
    owned_ports=set()
    install(owned_ports)
    local_socketpair = threading.local()
    original_socketpair = socket.socketpair
    def isolated_socketpair(*args, **kwargs):
        local_socketpair.active = True
        try:
            return original_socketpair(*args, **kwargs)
        finally:
            local_socketpair.active = False
    socket.socketpair = isolated_socketpair
    original_bind=socket.socket.bind
    def bind_owned(sock,address):
        result=original_bind(sock,address)
        if isinstance(address,tuple) and address[0]=='127.0.0.1' and address[1]==0:
            owned_ports.add(sock.getsockname()[1])
        return result
    socket.socket.bind=bind_owned
    original_connect_ex=socket.socket.connect_ex
    def connect_ex_isolated(sock,address):
        if isinstance(address,tuple) and address[0]=='127.0.0.1' and address[1] in owned_ports:
            return original_connect_ex(sock,address)
        return 10061  # WSAECONNREFUSED: synthetic unavailable external endpoint.
    socket.socket.connect_ex=connect_ex_isolated
    base = Path.cwd().resolve()
    allowed = [base, Path(sys.base_prefix).resolve()]
    def inside(path, roots):
        if str(path).lower() in {os.devnull.lower(), 'nul'}:
            return True
        if isinstance(path, int):
            return True
        try:
            return any(Path(path).resolve().is_relative_to(root) for root in roots)
        except (ValueError, TypeError, OSError):
            return False
    def guard(event, args):
        if event in {'socket.connect','socket.bind','socket.getaddrinfo','subprocess.Popen','os.system','os.startfile','os.startfile/2'}:
            if event in {'socket.connect','socket.bind','socket.getaddrinfo'} and getattr(local_socketpair, 'active', False):
                return  # Standard-library event-loop wakeup socketpair only.
            if event=='socket.bind' and args[1][0]=='127.0.0.1' and args[1][1]==0:
                return  # Disposable server gets an OS-assigned port.
            if event=='socket.connect' and args[1][0]=='127.0.0.1' and args[1][1] in owned_ports:
                return
            if event=='socket.getaddrinfo' and args[0]=='127.0.0.1' and args[1] in owned_ports:
                return
            if event=='subprocess.Popen':
                dashboard=subprocess.list2cmdline([sys.executable, str(base/'tools'/'phase1_test_runner.py'), '--child', '--dashboard'])
                if args[0] in (None, sys.executable) and args[1] == dashboard:
                    return  # Exact isolated child, which installs these same guards.
                for folder in ('scripts','scratch'):
                    for script in (base/folder).glob('*.py'):
                        diagnostic=subprocess.list2cmdline([sys.executable,'-B',str(base/'tools'/'phase1_test_runner.py'),'--child','--script',str(script)])
                        if args[0] in (None,sys.executable) and args[1] == diagnostic:
                            return
                from playwright._impl._driver import compute_driver_executable
                driver, cli = compute_driver_executable()
                expected=subprocess.list2cmdline([driver, cli, 'run-driver'])
                if args[0] in (None, driver) and args[1] == expected:
                    return  # Playwright's driver only; CDP attachment is disabled.
            raise PermissionError('PHASE1_EXTERNAL_BOUNDARY:' + event)
        if event == 'open':
            path, mode, flags = args
            write = isinstance(flags, int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)
            if not inside(path, [base] if write else allowed):
                raise PermissionError('PHASE1_EXTERNAL_BOUNDARY:file')
        if event in {'os.remove','os.rmdir','os.mkdir','os.chmod'} and not inside(args[0], [base]):
            raise PermissionError('PHASE1_EXTERNAL_BOUNDARY:filesystem')
        if event in {'os.rename','os.link','os.symlink'} and not all(inside(p,[base]) for p in args[:2]):
            raise PermissionError('PHASE1_EXTERNAL_BOUNDARY:filesystem')
    sys.addaudithook(guard)
    if len(targets)==2 and targets[0]=='--script':
        import runpy
        import io
        from contextlib import redirect_stdout,redirect_stderr
        script=Path(targets[1]).resolve()
        if script.parent not in {base/'scripts',base/'scratch'}:
            raise ValueError('Diagnostic path outside script directories')
        # CLI scripts sometimes replace stdout; a private buffer contains this.
        stream=io.TextIOWrapper(io.BytesIO(),encoding='utf-8',write_through=True)
        with redirect_stdout(stream),redirect_stderr(stream):
            namespace=runpy.run_path(str(script),run_name='__main__')
            stream.flush()
            output=stream.buffer.getvalue().decode('utf-8',errors='replace')
        print(output)
        import re
        if re.search(r'(?im)(?:\[FAIL\]|\bFAILED\b|\bFAIL:|\bERROR:)',output):
            raise AssertionError('Diagnostic reported failures; inspect output')
        return 0
    if targets == ['--dashboard']:
        import runpy
        os.environ['QT_QPA_PLATFORM']='windows'
        runpy.run_path(str(base/'scripts'/'verify_dashboard_bridge.py'),run_name='__main__')
        return 0
    class Evidence:
        def __init__(self): self.items=[]; self.reports=[]; self.errors=[]
        def pytest_collection_finish(self, session): self.items=[i.nodeid for i in session.items]
        def pytest_collectreport(self, report):
            if report.failed:
                self.errors.append(str(report.longrepr))
                (base/'phase1_progress.json').write_text(json.dumps({'collected':self.items,'reports':self.reports,'collection_errors':self.errors}), encoding='utf-8')
        def pytest_runtest_logreport(self, report):
            self.reports.append({'nodeid':report.nodeid,'when':report.when,'outcome':report.outcome,'duration':report.duration,'traceback':str(report.longrepr) if report.failed else ''})
            (base/'phase1_progress.json').write_text(json.dumps({'collected':self.items,'reports':self.reports,'collection_errors':self.errors}), encoding='utf-8')
        @pytest.fixture(autouse=True)
        def closure_prerequisites(self,request,monkeypatch):
            from tools.phase1_closure_fixtures import contacts,discord,whatsapp,screen,installed_registry,sdk_web,shortcut
            module=Path(str(request.fspath)).name
            import actions.windows_whatsapp_desktop_executor as desktop_state
            for key,value in {'_CACHED_HWND':None,'_CACHED_WIN_HANDLE':None,'_CACHE_LAST_VERIFIED':0}.items():
                monkeypatch.setattr(desktop_state,key,value)
            contacts(monkeypatch,module)
            if module=='test_sdk.py': sdk_web(monkeypatch)
            if request.node.name=='test_desktop_shortcut': shortcut(monkeypatch)
            if module in {'test_app_registry.py','test_universal_desktop_control.py'}:
                installed_registry(monkeypatch)
            if module=='test_windows_whatsapp_desktop.py' or (module=='test_whatsapp_upgrade.py' and request.node.name=='test_send_message_routes_to_whatsapp') or (module=='test_whatsapp_full_action_automation.py' and request.node.name=='test_tool_registry_whatsapp_execution'):
                whatsapp(monkeypatch,request.node.name)
            if module=='test_runtime_routing_fixes.py' and request.node.name in {'test_screen_analysis_execution_and_observation','test_screen_conversation_multiturn_context'}:
                screen(monkeypatch)
            cleanup=None
            if (module=='test_communication.py' and request.node.name=='test_discord_tool') or (module=='test_universal_control.py' and (request.node.name.startswith('test_discord_') or request.node.name in {'test_contextual_follow_up_execution','test_process_user_command_discord_mute'})):
                cleanup=discord(monkeypatch)
            yield
            if cleanup: cleanup()
        @pytest.fixture(autouse=True)
        def dashboard_child(self,request,monkeypatch):
            if request.node.name == 'test_actual_qt_webchannel_executes_each_chat_input_once':
                original_run=subprocess.run
                def isolated_run(command,**kwargs):
                    if command == [sys.executable,'scripts/verify_dashboard_bridge.py']:
                        command=[sys.executable,str(base/'tools'/'phase1_test_runner.py'),'--child','--dashboard']
                    return original_run(command,**kwargs)
                monkeypatch.setattr(subprocess,'run',isolated_run)
            yield
        @pytest.fixture(autouse=True)
        def synthetic_desktop(self,request,monkeypatch):
            names={'test_universal_app_launcher.py','test_universal_control.py','test_universal_desktop_control.py','test_universal_social_automation.py','test_app_first_whatsapp_routing.py','test_app_registry.py','test_web_first_master.py','test_addressing.py','test_runtime_routing_fixes.py'}
            if Path(str(request.fspath)).name in names or request.node.name == 'test_open_app_structured_whatsapp_no_no_app_found':
                from tools.phase1_desktop_fixture import install as desktop
                state,_=desktop(monkeypatch)
                if request.node.name in {'test_whatsapp_open_app_structured_no_attribute_error','test_whatsapp_open_app_tool_handler','test_open_whatsapp_app_first_native','test_open_app_structured_whatsapp_no_no_app_found'}:
                    state['launch']('whatsapp.exe')
            yield
        @pytest.fixture(autouse=True)
        def process_exit_boundary(self,request,monkeypatch):
            if request.node.nodeid.startswith('tests/test_real_startup.py::'):
                from unittest.mock import Mock
                exit_request=Mock()
                monkeypatch.setattr(os,'_exit',exit_request)
                yield
                exit_request.assert_not_called()
            else:
                yield
    evidence=Evidence()
    rc=pytest.main(['-q','--capture=sys','-p','no:cacheprovider','--log-file='+str(base/'pytest.log'),*targets], plugins=[evidence])
    (base/'phase1_progress.json').write_text(json.dumps({'collected':evidence.items,'reports':evidence.reports,'collection_errors':evidence.errors,'completed':True}), encoding='utf-8')
    return int(rc)


def main():
    label=sys.argv[1]
    targets=sys.argv[2:] or ['tests']
    out=ROOT/('PHASE1_RUN_'+label+'.json')
    if out.exists(): raise RuntimeError('Evidence file already exists')
    with tempfile.TemporaryDirectory(prefix='jarvis_phase1_') as tmp:
        base=Path(tmp)
        for src in ROOT.rglob('*'):
            rel=src.relative_to(ROOT)
            if any(p in {'.git','BACKUPS','__pycache__','.venv','venv','graphify-out','.agents'} for p in rel.parts): continue
            if src.is_file() and (src.suffix=='.py' or rel.parts[0]=='assets' and src.suffix in {'.html','.js','.css','.png','.jpg','.glb','.ico'}):
                dest=base/rel; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dest)
        for directory in ['config','memory','data','logs','temp','Desktop','Documents','Downloads','Pictures','Music','Videos']: (base/directory).mkdir(exist_ok=True)
        chrome=base/'Google'/'Chrome'/'User Data'
        (chrome/'Default').mkdir(parents=True)
        (chrome/'Local State').write_text(json.dumps({'profile':{'info_cache':{'Default':{'name':'Yajat','user_name':'fixture@example.invalid'}}}}),encoding='utf-8')
        (base/'config'/'important_contacts.json').write_text(json.dumps({'important_contacts':['Mumma','Papa'],'contact_aliases':{'mom':{'display_name':'Mumma','aliases':['mummy','mom','maa','mother']},'dad':{'display_name':'Papa','aliases':['dad','papa']}}}),encoding='utf-8')
        # Seed public schedule expectations and synthetic attendance only.
        fixture = {"college_mode_enabled": True, "timetable": {
            "Monday": [{"course":"CSD 1001","time":"12:45 - 14:10","room":"G201"}],
            "Tuesday": [{"course":"PHY 1011","time":"14:00 - 16:00","room":"ROOM UNVERIFIED","room_verified":False}]},
            "assignments":[{"id":"ASG-1","title":"Fixture assignment"}],
            "attendance":{"CSD 1001":{"attended":9,"total":10}},
            "user_overrides":{"locked":True,"source":"USER_OVERRIDE"},"courses":[]}
        # Synthetic five-day workload and six course totals for the schedule/attendance contracts.
        timetable = fixture["timetable"]
        timetable["Tuesday"][0]["session"] = "P9"
        for day, count in (("Monday", 4), ("Tuesday", 3), ("Wednesday", 3), ("Thursday", 3), ("Friday", 3)):
            rows = timetable.setdefault(day, [])
            while len(rows) < count:
                hour = 14 + len(rows)
                rows.append({"course": "Fixture Seminar", "time": f"{hour}:00 - {hour}:45", "room": "T1"})
        fixture.update(attendance_official=False, attendance_source="USER_REPORTED",
                       attendance={course: {"attended": n, "total": total} for course, n, total in [
                           ("CSD 1001", 18, 20), ("PHY 1011", 16, 20), ("Fixture A", 14, 16),
                           ("Fixture B", 14, 16), ("Fixture C", 14, 16), ("Fixture D", 14, 15)]})
        academic = base/"JARVIS"/"profiles"/"default"/"academic"/"config"
        academic.mkdir(parents=True)
        (academic/"college_intelligence.user.json").write_text(json.dumps({"email":"student@example.edu"}))
        (academic/"college_schedule.json").write_text(json.dumps(fixture),encoding="utf-8")
        runtime = json.loads((ROOT/"config"/"runtime.json").read_text(encoding="utf-8"))
        (base/"config"/"runtime.json").write_text(json.dumps({k:runtime[k] for k in ("voice_name","live_model")}),encoding="utf-8")
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','PATH','PATHEXT','COMSPEC'}}
        env.update(PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",TEMP=tmp,TMP=tmp,USERPROFILE=tmp,APPDATA=tmp,LOCALAPPDATA=tmp,PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHONDONTWRITEBYTECODE='1',QT_QPA_PLATFORM='offscreen')
        cached=Path(os.environ.get('LOCALAPPDATA',''))/'ms-playwright'
        binaries=sorted(cached.glob('chromium-*/chrome-win64/chrome.exe'))
        if binaries: env['PHASE1_CHROMIUM']=str(binaries[-1])
        # Capture actual repository ancestry before entering the isolated source copy.
        env["PHASE1_GIT_LINEAGE"] = subprocess.check_output(
            ["git", "log", "--format=%H"], cwd=ROOT, text=True).strip()
        command=[sys.executable,'-B',str(base/'tools/phase1_test_runner.py'),'--child',*targets]
        started=time.monotonic()
        ledger=base/'phase1_progress.json'
        with (base/'runner.stdout').open('w',encoding='utf-8') as stdout, (base/'runner.stderr').open('w',encoding='utf-8') as stderr:
            import psutil
            process=subprocess.Popen(command,cwd=base,env=env,stdout=stdout,stderr=stderr)
            owner=psutil.Process(process.pid)
            descendants={}
            last_progress=time.monotonic()
            stamp=None
            timed_out=False
            while process.poll() is None:
                try:
                    for descendant in owner.children(recursive=True) if owner else []:
                        descendants[(descendant.pid,descendant.create_time())]=descendant
                except psutil.NoSuchProcess:
                    owner=None
                current=ledger.stat().st_mtime_ns if ledger.exists() else None
                if current != stamp:
                    stamp=current; last_progress=time.monotonic()
                if time.monotonic()-last_progress > 60 or time.monotonic()-started > 900:
                    timed_out=True
                    process.terminate()
                    process.wait(timeout=10)
                    break
                time.sleep(.2)
            cleaned=[]
            cleanup_errors=[]
            for descendant in descendants.values():
                try:
                    if descendant.is_running():
                        descendant.terminate()
                        cleaned.append(descendant.pid)
                except psutil.NoSuchProcess:
                    continue
                except psutil.AccessDenied:
                    cleanup_errors.append({'pid':descendant.pid,'error':'AccessDenied during termination'})
            for descendant in descendants.values():
                try:
                    descendant.wait(timeout=3)
                except psutil.NoSuchProcess:
                    pass
                except (psutil.AccessDenied,psutil.TimeoutExpired) as exc:
                    cleanup_errors.append({'pid':descendant.pid,'error':type(exc).__name__+' during wait'})
            result={'exit_code':process.returncode,'timeout':timed_out,
                    'cleanup_errors':cleanup_errors,
                    'owned_descendants_cleaned':cleaned,
                    'stdout':(base/'runner.stdout').read_text(encoding='utf-8',errors='replace'),
                    'stderr':(base/'runner.stderr').read_text(encoding='utf-8',errors='replace')}
        result.update(seconds=time.monotonic()-started,command=command,python=sys.version,targets=targets)
        ledger=base/'phase1_progress.json'
        if ledger.exists(): result['evidence']=json.loads(ledger.read_text(encoding='utf-8'))
        registry_rows=base/'phase1_registry_rows.json'
        if registry_rows.exists(): result['registry']=json.loads(registry_rows.read_text(encoding='utf-8'))
        performance=base/'phase1_performance.json'
        if performance.exists(): result['performance']=json.loads(performance.read_text(encoding='utf-8'))
        out.write_text(json.dumps(result,indent=2),encoding='utf-8')
        print('Evidence:',out.name,'exit:',result['exit_code'],'seconds:',round(result['seconds'],2))
        print(result['stdout'][-2500:])
        print(result['stderr'][-1200:])


if __name__=='__main__':
    if sys.argv[1]=='--child': raise SystemExit(child(sys.argv[2:]))
    main()
