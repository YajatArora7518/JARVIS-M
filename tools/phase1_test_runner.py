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


class ProgressLedger:
    """Publish complete checkpoints without serializing the full suite on every hook."""
    def __init__(self, base):
        self.path = base / 'phase1_progress.json'
        self.next_flush = 0

    def publish(self, evidence, *, force=False, completed=False):
        now = time.monotonic()
        if not (force or completed) and now < self.next_flush:
            return
        data = dict(collected=evidence.items, reports=evidence.reports,
                    collection_errors=evidence.errors)
        if completed:
            data['completed'] = True
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(data), encoding='utf-8')
        # A Windows reader may briefly deny replacement while viewing progress.
        for delay in (0.01, 0.03, 0.06, None):
            try:
                temp.replace(self.path)
                break
            except PermissionError:
                if delay is None:
                    raise
                time.sleep(delay)
        self.next_flush = now + 0.5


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
    probe = base / "tools" / "isolated_storage_probe.py"
    probe_bytes = probe.read_bytes()
    probe_commands = {subprocess.list2cmdline([sys.executable, "-I", "-B", str(probe), mode, "--rc-smoke"])
                      for mode in ("read", "write")}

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
                if args[0] in (None, sys.executable) and args[1] in probe_commands:
                    from core.smoke_isolation import check
                    env = args[3]
                    if not env or args[2] != str(base) or probe.read_bytes() != probe_bytes:
                        raise PermissionError("Unexpected probe context")
                    root, _ = check(env)
                    if not root.is_relative_to(base) or env.get("JARVIS_CLOUD_AI") != "false":
                        raise PermissionError("Unexpected probe root")
                    for key in ("JARVIS_REAL_USERPROFILE", "JARVIS_REAL_HOME"):
                        if key in env and Path(env[key]).resolve() != root.parent / "real_user":
                            raise PermissionError("Unexpected probe fixture")
                    return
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
    ledger = ProgressLedger(base)
    class Evidence:
        def __init__(self): self.items=[]; self.reports=[]; self.errors=[]
        def pytest_collection_finish(self, session): self.items=[i.nodeid for i in session.items]
        def pytest_collectreport(self, report):
            if report.failed:
                self.errors.append(str(report.longrepr))
                ledger.publish(self, force=True)
        def pytest_runtest_logreport(self, report):
            self.reports.append({'nodeid':report.nodeid,'when':report.when,'outcome':report.outcome,'duration':report.duration,'traceback':str(report.longrepr) if report.failed else ''})
            ledger.publish(self, force=report.failed)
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
    ledger.publish(evidence, completed=True)
    return int(rc)


def poll_descendants(owner, descendants, psutil, stats=None):
    """Track owned child workers while distinguishing short-lived exits from real errors."""
    try:
        children = owner.children(recursive=True)
    except psutil.NoSuchProcess:
        if isinstance(stats, dict):
            stats["disappeared"] = stats.get("disappeared", 0) + 1
        return None
    except psutil.AccessDenied as exc:
        return ("AccessDenied", getattr(exc, "winerror", None))
    except (OSError, psutil.Error) as exc:
        return (type(exc).__name__, getattr(exc, "winerror", None))

    for descendant in children:
        try:
            identity = (descendant.pid, descendant.create_time())
            if identity not in descendants:
                try:
                    name = descendant.name()
                except psutil.AccessDenied:
                    name = None
                except psutil.NoSuchProcess:
                    if isinstance(stats, dict):
                        stats["disappeared"] = stats.get("disappeared", 0) + 1
                    continue
                descendants[identity] = (descendant, name)
        except psutil.NoSuchProcess:
            if isinstance(stats, dict):
                stats["disappeared"] = stats.get("disappeared", 0) + 1
            continue
        except psutil.AccessDenied as exc:
            return ("AccessDenied", getattr(exc, "winerror", None))
        except (OSError, psutil.Error) as exc:
            return (type(exc).__name__, getattr(exc, "winerror", None))
    return None


def _verify_descendant_identity(descendant, recorded_create_time, psutil):
    """Verify (pid, create_time) still refers to the owned worker rather than OS PID reuse."""
    try:
        if not descendant.is_running():
            return "EXITED"
        if abs(descendant.create_time() - recorded_create_time) > 0.05:
            return "PID_REUSED"
        return "ALIVE"
    except psutil.NoSuchProcess:
        return "EXITED"
    except psutil.AccessDenied:
        return "ACCESS_DENIED"


def run_status(result):
    """Make a failed child, watchdog timeout or genuine cleanup error visible to CI."""
    if result.get("timeout"):
        return 124
    code = int(result.get("pytest_exit_code", result.get("exit_code", 0)) or 0)
    if code:
        return code
    return 1 if result.get("cleanup_errors") else 0


def cleanup_descendants(descendants, psutil):
    """Recheck PID + create_time of every observed child and terminate remaining orphans."""
    cleaned = []
    cleanup_errors = []
    pid_reuse_skipped = 0
    for (pid, ctime), (descendant, name) in list(descendants.items()):
        state = _verify_descendant_identity(descendant, ctime, psutil)
        if state == "EXITED":
            continue
        if state == "PID_REUSED":
            pid_reuse_skipped += 1
            continue
        if state == "ACCESS_DENIED":
            cleanup_errors.append({"pid": pid, "name": name, "error": "AccessDenied during ownership check"})
            continue
        try:
            descendant.terminate()
            cleaned.append(pid)
        except psutil.NoSuchProcess:
            continue
        except psutil.AccessDenied:
            if _verify_descendant_identity(descendant, ctime, psutil) == "ALIVE":
                cleanup_errors.append({"pid": pid, "name": name, "error": "AccessDenied during termination"})

    for (pid, ctime), (descendant, name) in list(descendants.items()):
        state = _verify_descendant_identity(descendant, ctime, psutil)
        if state != "ALIVE":
            continue
        try:
            descendant.wait(timeout=3)
        except psutil.NoSuchProcess:
            continue
        except psutil.TimeoutExpired:
            try:
                if _verify_descendant_identity(descendant, ctime, psutil) == "ALIVE":
                    descendant.kill()
                    if pid not in cleaned:
                        cleaned.append(pid)
                    descendant.wait(timeout=2)
                    if _verify_descendant_identity(descendant, ctime, psutil) == "ALIVE":
                        cleanup_errors.append({"pid": pid, "name": name, "error": "ProcessSurvivedKill"})
            except psutil.NoSuchProcess:
                continue
            except (psutil.AccessDenied, psutil.TimeoutExpired) as exc:
                if _verify_descendant_identity(descendant, ctime, psutil) == "ALIVE":
                    cleanup_errors.append({"pid": pid, "name": name, "error": f"{type(exc).__name__} during wait"})
        except psutil.AccessDenied as exc:
            if _verify_descendant_identity(descendant, ctime, psutil) == "ALIVE":
                cleanup_errors.append({"pid": pid, "name": name, "error": f"{type(exc).__name__} during wait"})

    return cleaned, cleanup_errors, pid_reuse_skipped


def main():
    label=sys.argv[1]
    targets=sys.argv[2:] or ['tests']
    out=ROOT/('PHASE1_RUN_'+label+'.json')
    if out.exists(): raise RuntimeError('Evidence file already exists')
    with tempfile.TemporaryDirectory(prefix='jarvis_phase1_') as tmp:
        base=Path(tmp)
        from release_guard import input_files
        for src in input_files(ROOT):
            rel=src.relative_to(ROOT)
            if any(p in {'.git','BACKUPS','__pycache__','.venv','venv','graphify-out','.agents'} for p in rel.parts): continue
            if src.is_file() and (src.suffix=='.py' or rel.parts[0]=='assets' and src.suffix in {'.html','.js','.css','.png','.jpg','.glb','.ico','.svg','.json'}):
                dest=base/rel; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dest)
        # These public documentation fixtures are checked by compatibility tests.
        for rel in (".gitignore", ".env.example", "LICENSE", "README.md", "FRIEND_SETUP_GUIDE.md",
                    "docs/LIMITS.md", "docs/CLEAN_SNAPSHOT.md", "config/api_keys.example.json",
                    "config/important_contacts.example.json", "docs/LIMITS_AND_PRIVACY.md", "evidence/0.12.2/TOOL_MIGRATION_73_TO_31.csv",
                    "evidence/0.12.2/STATUS_REGISTRY.csv"):
            target = base / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, target)
        for directory in ['config','memory','data','logs','temp','Desktop','Documents','Downloads','Pictures','Music','Videos']: (base/directory).mkdir(exist_ok=True)
        chrome=base/'Google'/'Chrome'/'User Data'
        (chrome/'Default').mkdir(parents=True)
        (chrome/'Local State').write_text(json.dumps({'profile':{'info_cache':{'Default':{'name':'TestUser','user_name':'fixture@example.invalid'}}}}),encoding='utf-8')
        (base/'config'/'important_contacts.json').write_text(json.dumps({'important_contacts':['Mumma','Papa'],'contact_aliases':{'mom':{'display_name':'Mumma','aliases':['mummy','mom','maa','mother']},'dad':{'display_name':'Papa','aliases':['dad','papa']}}}),encoding='utf-8')
        from phase1_closure_fixtures import seed_academic_schedule
        seed_academic_schedule(base/"JARVIS"/"profiles"/"default"/"academic"/"config")
        runtime = json.loads((ROOT/"config"/"runtime.json").read_text(encoding="utf-8"))
        (base/"config"/"runtime.json").write_text(json.dumps({k:runtime[k] for k in ("voice_name","live_model","local_wake_gate","local_speech_fallback","allow_robotic_voice_fallback","natural_voice_live_fallback","voice_use_windows_when_charon_unavailable","prefer_indic_voice","natural_voice_backend","tts_fallback_models") if k in runtime}),encoding="utf-8")
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','PATH','PATHEXT','COMSPEC'}}
        import uuid
        uid = str(uuid.uuid4())
        env.update(HOME=tmp, JARVIS_CLOUD_AI="false", JARVIS_RC_INVESTIGATION="1", JARVIS_PROFILE_ID=uid)
        env.update(PYTHON_KEYRING_BACKEND="keyring.backends.null.Keyring",TEMP=tmp,TMP=tmp,USERPROFILE=tmp,APPDATA=tmp,LOCALAPPDATA=tmp,PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHONDONTWRITEBYTECODE='1',QT_QPA_PLATFORM='offscreen')
        cached=Path(os.environ.get('LOCALAPPDATA', tmp))/'ms-playwright'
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
            snapshot_errors = {}
            poll_stats = {"disappeared": 0}
            while process.poll() is None:
                issue = poll_descendants(owner, descendants, psutil, stats=poll_stats)
                if issue:
                    snapshot_errors[issue] = snapshot_errors.get(issue, 0) + 1
                current=ledger.stat().st_mtime_ns if ledger.exists() else None
                if current != stamp:
                    stamp=current; last_progress=time.monotonic()
                if time.monotonic()-last_progress > 60 or time.monotonic()-started > 900:
                    timed_out=True
                    process.terminate()
                    process.wait(timeout=10)
                    break
                time.sleep(.2)
            cleaned, cleanup_errors, pid_reuse_skipped = cleanup_descendants(descendants, psutil)
            for (kind, code), count in snapshot_errors.items():
                cleanup_errors.append(dict(error=kind, winerror=code, snapshots=count))
            stdout_txt = (base / "runner.stdout").read_text(encoding="utf-8", errors="replace")
            stderr_txt = (base / "runner.stderr").read_text(encoding="utf-8", errors="replace")
            qt_ctx_loss = stdout_txt.count("QWindowsGLContext") + stderr_txt.count("QWindowsGLContext") + stdout_txt.lower().count("context lost") + stderr_txt.lower().count("context lost")
            pytest_exit_code = int(process.returncode if process.returncode is not None else 1)
            wrapper_exit_code = run_status({"timeout": timed_out, "pytest_exit_code": pytest_exit_code, "cleanup_errors": cleanup_errors})
            result = {
                "exit_code": pytest_exit_code,
                "pytest_exit_code": pytest_exit_code,
                "wrapper_exit_code": wrapper_exit_code,
                "timeout": timed_out,
                "cleanup_errors": cleanup_errors,
                "snapshot_disappeared_count": poll_stats["disappeared"],
                "pid_reuse_skipped": pid_reuse_skipped,
                "qt_context_loss_count": qt_ctx_loss,
                "owned_descendants_cleaned": cleaned,
                "stdout": stdout_txt,
                "stderr": stderr_txt,
            }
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
        return run_status(result)


if __name__=='__main__':
    if sys.argv[1]=='--child': raise SystemExit(child(sys.argv[2:]))
    if os.name == "nt":
        from release_guard import writer
        with writer():
            raise SystemExit(main())
    raise SystemExit(main())
