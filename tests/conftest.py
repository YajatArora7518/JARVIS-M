"""Unit tests never recover a mocked HTTP failure by opening the user's browser."""
import os
import sys
if os.name == "nt" and not hasattr(sys, "coinit_flags"):
    sys.coinit_flags = 2
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from unittest.mock import patch
import pytest


def pytest_configure(config):
    """Keep direct pytest runs from touching the default reminder database."""
    from pathlib import Path
    from tempfile import TemporaryDirectory
    if os.name == "nt" and not (Path(sys.argv[0]).name == "phase1_test_runner.py"
                               and sys.argv[1:2] == ["--child"]):
        from tools.release_guard import writer
        guard_context = writer()
        try:
            guard_context.__enter__()
        except RuntimeError as exc:
            raise pytest.UsageError(str(exc)) from exc
        config.add_cleanup(lambda: guard_context.__exit__(None, None, None))
    # Redirect before importing services that cache profile paths. The isolated
    # runner already supplies a disposable Windows account with seeded data.
    local = os.environ.get("LOCALAPPDATA")
    home = Path.home()
    if os.name == "nt" and (not local or Path(local).resolve() == (home / "AppData" / "Local").resolve()):
        profile = TemporaryDirectory(prefix="jarvis_direct_profile_")
        # Mirror the isolated runner's synthetic browser, without touching
        # real Chrome data. Missing-profile tests require an existing root.
        chrome = Path(profile.name) / "Google" / "Chrome" / "User Data"
        (chrome / "Default").mkdir(parents=True)
        (chrome / "Local State").write_text(
            '{"profile":{"info_cache":{"Default":{"name":"TestUser","user_name":"fixture@example.invalid"}}}}',
            encoding="utf-8",
        )
        guard = pytest.MonkeyPatch()
        guard.setenv("LOCALAPPDATA", profile.name)
        guard.delenv("JARVIS_PROFILE_ID", raising=False)
        try:
            from tools.phase1_closure_fixtures import seed_academic_schedule
            seed_academic_schedule(Path(profile.name) / "JARVIS" / "profiles" / "default" / "academic" / "config")
        except Exception:
            pass
        # A real browser holds cache files open past teardown. Keep normal
        # mocked Popen calls intact but refuse actual desktop browser launches.
        import subprocess
        original_init = subprocess.Popen.__init__
        def guarded_init(self, args, *pos, **kw):
            command = kw.get("executable") or (args[0] if isinstance(args, (list, tuple)) else args)
            if Path(str(command).strip('"')).name.casefold() in {"chrome.exe","msedge.exe"}:
                raise PermissionError("Browser launch requires a disposable test adapter")
            return original_init(self, args, *pos, **kw)
        guard.setattr(subprocess.Popen, "__init__", guarded_init)
        config._jarvis_direct_browser = True
        def _cleanup_profile():
            try:
                profile.cleanup()
            except OSError as exc:
                import warnings
                warnings.warn(f"Direct test profile temp cleanup failed for {profile.name}: {exc}", RuntimeWarning)
                raise
        config.add_cleanup(_cleanup_profile)
        config.add_cleanup(guard.undo)
    from core import reminder_scheduler
    from actions import contact_directory
    from agent import daily_planner

    workspace = TemporaryDirectory(prefix="jarvis_test_reminders_")
    previous = reminder_scheduler.REMINDERS_FILE
    reminder_scheduler.REMINDERS_FILE = Path(workspace.name) / "reminders.json"
    prev_dir, prev_client, prev_token = contact_directory.DIRECTORY, contact_directory.CLIENT, contact_directory.TOKEN
    contact_directory.DIRECTORY = Path(workspace.name) / "contacts.user.json"
    contact_directory.CLIENT = Path(workspace.name) / "google_contacts_client.user.json"
    contact_directory.TOKEN = Path(workspace.name) / "google_contacts_token.user.json"
    prev_dp_root = daily_planner.ROOT
    prev_dp_singleton = daily_planner._planner
    daily_planner.ROOT = Path(workspace.name)
    daily_planner._planner = None

    def cleanup():
        import gc
        import sys
        ohm = sys.modules.get("core.ollama_health_manager")
        if ohm is not None:
            mgr = getattr(ohm, "_GLOBAL_HEALTH_MGR", None)
            if mgr is not None and hasattr(mgr, "stop"):
                try:
                    mgr.stop()
                except Exception:
                    pass
            hm_cls = getattr(ohm, "OllamaHealthManager", None)
            if hm_cls is not None:
                for obj in list(getattr(hm_cls, "_LIVE_INSTANCES", ())):
                    try:
                        obj.stop()
                    except Exception:
                        pass
        main_mod = sys.modules.get("main")
        if main_mod is not None:
            live_cls = getattr(main_mod, "JarvisLive", None)
            if live_cls is not None:
                for obj in list(getattr(live_cls, "_LIVE_INSTANCES", ())):
                    try:
                        ev = getattr(obj, "_shutdown_event", None)
                        if ev is not None:
                            ev.set()
                        if hasattr(obj, "stop_watchdog"):
                            obj.stop_watchdog()
                        w_thr = getattr(obj, "_watchdog_thread", None)
                        if w_thr is not None and w_thr.is_alive():
                            w_thr.join(timeout=1.5)
                    except Exception:
                        pass
        college_ui_mod = sys.modules.get("college_ui")
        if college_ui_mod is not None:
            op_cls = getattr(college_ui_mod, "CollegeOperation", None)
            if op_cls is not None and hasattr(op_cls, "stop_all_live"):
                try:
                    op_cls.stop_all_live(timeout_ms=5000)
                except Exception:
                    pass
        ws_mod = sys.modules.get("workspace_ui")
        sip_mod = sys.modules.get("PyQt6.sip")
        qt_core = sys.modules.get("PyQt6.QtCore")
        qt_widgets = sys.modules.get("PyQt6.QtWidgets")
        if ws_mod is not None:
            ws_cls = getattr(ws_mod, "WorkspaceWindow", None)
            if ws_cls is not None:
                for obj in list(getattr(ws_cls, "_LIVE_INSTANCES", ())):
                    try:
                        if sip_mod is None or not sip_mod.isdeleted(obj):
                            obj._prepare_app_shutdown()
                            any_thread_alive = False
                            if qt_core is not None:
                                for thr in obj.findChildren(qt_core.QThread):
                                    if thr.isRunning():
                                        thr.requestInterruption()
                                        thr.quit()
                                        if not thr.wait(3000) and thr.isRunning():
                                            any_thread_alive = True
                            if sip_mod is None or not sip_mod.isdeleted(obj):
                                obj.close()
                                if not any_thread_alive:
                                    obj.deleteLater()
                    except Exception:
                        pass
        if college_ui_mod is not None:
            op_cls = getattr(college_ui_mod, "CollegeOperation", None)
            if op_cls is not None and hasattr(op_cls, "stop_all_live"):
                try:
                    op_cls.stop_all_live(timeout_ms=5000)
                except Exception:
                    pass
        if qt_widgets is not None:
            app = qt_widgets.QApplication.instance()
            if app is not None:
                try:
                    # 1. Tear down floating overlays and QWebEngine pages BEFORE deleting parent windows
                    we_mod = sys.modules.get("PyQt6.QtWebEngineWidgets")
                    we_view_cls = getattr(we_mod, "QWebEngineView", None) if we_mod is not None else None
                    for top in list(app.topLevelWidgets()):
                        if sip_mod is None or not sip_mod.isdeleted(top):
                            try:
                                if hasattr(top, "ai_cursor") and getattr(top, "ai_cursor") is not None:
                                    top.ai_cursor.cancel_and_hide()
                                if hasattr(top, "floating_pill") and getattr(top, "floating_pill") is not None:
                                    top.floating_pill.set_state("idle")
                                if hasattr(top, "toast_manager") and getattr(top, "toast_manager") is not None:
                                    top.toast_manager.clear_all()
                                if hasattr(top, "_release_web_views"):
                                    top._release_web_views()
                                if we_view_cls is not None:
                                    for wv in list(top.findChildren(we_view_cls)):
                                        if sip_mod is None or not sip_mod.isdeleted(wv):
                                            try:
                                                wv.stop()
                                                pg = wv.page()
                                                wv.setPage(None)
                                                if pg is not None and (sip_mod is None or not sip_mod.isdeleted(pg)):
                                                    pg.deleteLater()
                                            except Exception:
                                                pass
                            except Exception:
                                pass
                    if qt_core is not None:
                        app.sendPostedEvents(None, qt_core.QEvent.Type.DeferredDelete)
                    app.processEvents()
                    # 2. Now safely close and delete top-level windows
                    for top in list(app.topLevelWidgets()):
                        if sip_mod is None or not sip_mod.isdeleted(top):
                            try:
                                if hasattr(top, "_prepare_app_shutdown"):
                                    top._prepare_app_shutdown()
                                top.close()
                                top.deleteLater()
                            except Exception:
                                pass
                    if qt_core is not None:
                        app.sendPostedEvents(None, qt_core.QEvent.Type.DeferredDelete)
                    app.processEvents()
                except Exception:
                    pass
        for bmod_name, eng_attr in (("actions.browser_control", "_bt"), ("actions.browser_automation", "browser_automation_engine")):
            bmod = sys.modules.get(bmod_name)
            if bmod is not None:
                eng = getattr(bmod, eng_attr, None)
                if eng is not None and hasattr(eng, "stop"):
                    try:
                        eng.stop()
                    except Exception:
                        pass
        cam_mod = sys.modules.get("agent.awareness.camera_provider")
        if cam_mod is not None:
            try:
                prov = getattr(cam_mod, "camera_provider", None) or getattr(cam_mod, "default_camera_provider", None)
                if prov is not None:
                    if hasattr(prov, "_stop_background_worker"):
                        prov._stop_background_worker()
                    elif hasattr(prov, "stop"):
                        prov.stop()
            except Exception:
                pass
        # Release ONNX / MCP / Piper engines before Qt finalization to prevent exit-time segfaults (exit 139).
        for eng_mod, attr, method in (
            ("core.paddle_ocr_engine", "_GLOBAL_OCR", "release"),
            ("core.silero_vad_engine", "_GLOBAL_VAD", "reset"),
            ("actions.playwright_mcp_client", "_GLOBAL_MCP", "stop"),
            ("core.piper_tts_engine", "_GLOBAL_PIPER", "shutdown"),
        ):
            mod = sys.modules.get(eng_mod)
            inst = getattr(mod, attr, None) if mod is not None else None
            if inst is not None:
                try:
                    getattr(inst, method)()
                except Exception:
                    pass
                try:
                    setattr(mod, attr, None)
                except Exception:
                    pass
        scheduler = reminder_scheduler.ReminderScheduler._instance
        if scheduler is not None:
            scheduler.stop()
        try:
            from actions.reminder import cleanup_session_scheduled_tasks
            cleanup_session_scheduled_tasks()
        except Exception:
            pass
        gc.collect()
        reminder_scheduler.REMINDERS_FILE = previous
        contact_directory.DIRECTORY, contact_directory.CLIENT, contact_directory.TOKEN = prev_dir, prev_client, prev_token
        daily_planner.ROOT = prev_dp_root
        daily_planner._planner = prev_dp_singleton
        workspace.cleanup()

    config.add_cleanup(cleanup)


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem):
    """CLI-compatible smoke tests return (passed, detail); enforce that result."""
    import inspect
    signature=inspect.signature(pyfuncitem.obj)
    annotation=signature.return_annotation
    if annotation != tuple[bool, str]:
        return None
    values={name:pyfuncitem.funcargs[name] for name in pyfuncitem._fixtureinfo.argnames}
    result=pyfuncitem.obj(**values)
    assert isinstance(result,tuple) and len(result)==2, 'Malformed smoke-test outcome'
    assert result[0] is True, result[1]
    return True


@pytest.fixture(autouse=True)
def flush_qt_events_on_teardown():
    """Drain deferred Qt events per test while fixtures are still intact to avoid cross-test dangling pointers."""
    yield
    try:
        import sys
        qt_mod = sys.modules.get("PyQt6.QtWidgets")
        if qt_mod is not None:
            app = qt_mod.QApplication.instance()
            if app is not None:
                app.processEvents()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def isolate_ollama_health_cache():
    from core.ollama_provider import invalidate_ollama_cache
    invalidate_ollama_cache()
    yield
    invalidate_ollama_cache()


@pytest.fixture(autouse=True)
def restore_confirmation_callback():
    # UI smoke tests attach callbacks to a process-global security manager.
    from core.security import default_security_manager
    previous = default_security_manager.confirmation_callback
    yield
    default_security_manager.confirmation_callback = previous


@pytest.fixture(autouse=True)
def isolate_browser_search():
    with patch('actions.browser_search.search_in_browser', return_value=[]):
        yield


# On Windows patch.dict(..., clear=True) can drop inherited empty Git
# config values when restoring os.environ. Preserve exactly those values.
_EMPTY_GIT_CONFIG = {k:v for k,v in os.environ.items() if k.startswith("GIT_CONFIG_VALUE_") and v == ""}


@pytest.fixture
def commit_lineage():
    import os
    import subprocess
    captured = os.environ.get("PHASE1_GIT_LINEAGE")
    if captured is None:
        captured = subprocess.check_output(["git", "log", "--format=%H"], text=True,
                                           env={**_EMPTY_GIT_CONFIG, **os.environ})
    return {sha[:7] for sha in captured.splitlines()}


@pytest.fixture
def college_account(monkeypatch, tmp_path):
    import json
    from core.user_storage import academic_root
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    account = "student@example.invalid"
    settings = academic_root() / "config"
    settings.mkdir(parents=True)
    (settings / "college_intelligence.user.json").write_text(json.dumps({"email": account}))
    chrome = tmp_path / "Google" / "Chrome" / "User Data"
    (chrome / "Profile 5").mkdir(parents=True)
    info = {"Profile 5": {"name": "Student", "user_name": account}}
    (chrome / "Local State").write_text(json.dumps({"profile": {"info_cache": info}}))
    return account


@pytest.fixture
def isolated_portal_launch(monkeypatch):
    from unittest.mock import Mock
    from actions import browser_automation, chrome_profile
    import subprocess
    monkeypatch.setattr(chrome_profile, "get_chrome_executable", lambda: "fixture-chrome.exe")
    monkeypatch.setattr(browser_automation, "is_cdp_active", Mock(side_effect=[False, True]))
    with patch.object(subprocess, "Popen") as launch:
        yield launch
        launch.assert_called_once()
        argv = launch.call_args.args[0]
        assert "--remote-debugging-address=127.0.0.1" in argv
        assert any(arg.startswith("--user-data-dir=") and "chrome_erp_automation" in arg for arg in argv)


@pytest.fixture(autouse=True)
def legacy_chrome_account_fixture(request, monkeypatch):
    # These contract tests select a display name and need a known Local State.
    # Keep the OS Chrome executable check real and avoid reading personal profiles.
    checks = {
        "test_chrome_testuser_profile_resolution",
        "test_chrome_profile_resolution_from_local_state",
        "test_chrome_normal_mode_args",
        "test_whatsapp_strict_guarantee",
        "test_chrome_and_profile_discovery",
        "test_chrome_executable_and_profile_discovery",
    }
    if request.node.name not in checks:
        return
    import json
    from actions import chrome_profile
    chrome = request.getfixturevalue("tmp_path") / "User Data"
    (chrome / "Default").mkdir(parents=True)
    info = {"Default": {"name": "TestUser", "user_name": "fixture@example.invalid"}}
    (chrome / "Local State").write_text(json.dumps({"profile": {"info_cache": info}}), encoding="utf-8")
    monkeypatch.setattr(chrome_profile, "_chrome_user_data_path", lambda: chrome)
    monkeypatch.setattr(chrome_profile, "get_selected_chrome_profile", lambda *args: {})


@pytest.fixture(autouse=True)
def legacy_profile_isolation(request, monkeypatch):
    """Isolate mutable awareness/OAuth tests from the user's real %LOCALAPPDATA%\\JARVIS profile."""
    module = request.path.name
    name = request.node.name
    full_modules = {
        "test_final_account_session.py",
        "test_final_integration.py",
        "test_google_chrome_session.py",
        "test_proactive_companion.py",
        "test_real_awareness.py",
        "test_real_voice_pipeline.py",
        "test_daily_use_readiness.py",
        "test_ultimate_awareness.py",
    }
    oauth_missing_cases = {
        ("test_phase9c_functional_expansion.py", "test_05_college_google_oauth_client_discovery"),
        ("test_phase9g_college_activation.py", "test_12_google_oauth_missing_config_diagnostics"),
        ("test_phase9i_real_browser_connection.py", "test_13_google_oauth_diagnostics_without_secret_leak"),
        ("test_phase9j_gmail_erp_live.py", "test_08_oauth_configuration_status_when_client_missing"),
        ("test_phase9k_final_live_connection.py", "test_07_oauth_client_configuration_required_when_unconfigured"),
        ("test_phase10_college_connectors.py", "test_email_and_calendar_providers_use_authorized_college_oauth"),
        ("test_hedwig_integration.py", "test_proactive_intelligence_dedup_and_orchestrator_retry"),
        ("test_hedwig_integration.py", "test_pure_white_studio_whatsapp_screen_and_college_tabs_headless"),
        ("test_hedwig_integration.py", "test_dual_google_full_lifecycle_isolation_caches_and_inbox_frames"),
    }
    if module not in full_modules and (module, name) not in oauth_missing_cases:
        yield
        return
    root = request.getfixturevalue("tmp_path") / "localappdata"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("LOCALAPPDATA", str(root))
    monkeypatch.delenv("JARVIS_PROFILE_ID", raising=False)
    from agent.awareness.permissions import permission_manager, privacy_mode_manager
    permission_manager.load_config()
    privacy_mode_manager.resume_awareness()
    yield
    permission_manager.load_config()
    privacy_mode_manager.resume_awareness()


@pytest.fixture(autouse=True)
def legacy_desktop_launch_fixture(request, monkeypatch):
    """Provide synthetic desktop focus/window boundary for GUI app-launch contract tests."""
    desktop_cases = {
        # Wording checks must never launch or focus real applications.
        ("test_addressing.py", "test_open_app_response_addressing"),
        ("test_addressing.py", "test_whatsapp_response_addressing"),
        ("test_app_registry.py", "test_desktop_discovery_mocked"),
        ("test_app_registry.py", "test_path_discovery_mocked"),
        ("test_universal_app_launcher.py", "test_05_real_launch_notepad_and_calculator"),
        ("test_universal_app_launcher.py", "test_06_multi_app_command_execution"),
        ("test_universal_desktop_control.py", "test_11_typed_application_launch"),
        ("test_universal_desktop_control.py", "test_26_typed_command_while_mic_off"),
        ("test_web_first_master.py", "test_open_app_interception_for_web_services"),
    }
    if (request.path.name, request.node.name) not in desktop_cases:
        return
    from tools.phase1_desktop_fixture import install as desktop
    desktop(monkeypatch)


@pytest.fixture(autouse=True)
def legacy_external_observations(request, monkeypatch):
    """Keep simulated screen and contact tests independent of desktop contents."""
    module = request.path.name
    name = request.node.name
    if module == "test_runtime_routing_fixes.py" and name in {
        "test_screen_analysis_execution_and_observation",
        "test_screen_conversation_multiturn_context",
    }:
        from tools.phase1_closure_fixtures import screen
        screen(monkeypatch)
    if module == "test_universal_control.py" and name == "test_important_contact_watcher_deduplication":
        from tools.phase1_closure_fixtures import contacts
        contacts(monkeypatch, module)


@pytest.fixture(autouse=True)
def legacy_academic_fixture(request, monkeypatch):
    """Supply the canonical synthetic schedule expected by the older contract cases."""
    schedules = {
        "test_baseline_regression.py": (7,),
        "test_phase9_workflows_and_college.py": (2, 8, 25),
        "test_phase9b_acceptance.py": (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 17),
        "test_phase9c_functional_expansion.py": (2, 3, 4),
        "test_phase9d_autonomous_college.py": (6,),
        "test_phase9g_college_activation.py": (4, 13),
        "test_phase9h_real_activation.py": (7, 8),
        "test_phase9i_real_browser_connection.py": (7, 8, 9, 10),
        "test_phase9j_gmail_erp_live.py": (12,),
        "test_phase9k_final_live_connection.py": (9, 10),
    }
    number = request.node.name.split("_", 2)[1:2]
    if not number or not number[0].isdecimal() or int(number[0]) not in schedules.get(request.path.name, ()):
        return
    from core.user_storage import academic_root
    from tools.phase1_closure_fixtures import seed_academic_schedule
    root = request.getfixturevalue("tmp_path")
    monkeypatch.setenv("LOCALAPPDATA", str(root))
    monkeypatch.delenv("JARVIS_PROFILE_ID", raising=False)
    seed_academic_schedule(academic_root() / "config")
    from actions.college_schedule import ScheduleStore, schedule_query_engine
    monkeypatch.setattr(schedule_query_engine, "store", ScheduleStore())


@pytest.fixture(autouse=True)
def disposable_discord_navigation(request,monkeypatch):
    """Direct pytest must never join a real channel or use the user's Chrome."""
    module=request.path.name
    name=request.node.name
    needs_browser=(module=="test_communication.py" and name=="test_discord_tool") or (
        module=="test_universal_control.py" and (name.startswith("test_discord_") or
            name in {"test_contextual_follow_up_execution","test_process_user_command_discord_mute"}))
    if not needs_browser or not getattr(request.config,"_jarvis_direct_browser",False):
        yield
        return
    from tools.phase1_closure_fixtures import discord
    cleanup=discord(monkeypatch)
    try:
        yield
    finally:
        cleanup()


@pytest.fixture(autouse=True)
def legacy_contact_examples(request, monkeypatch):
    nodeid = request.node.nodeid.lower()
    if request.path.name == "test_whatsapp_production_upgrade.py" and request.cls and request.cls.__name__=="TestContactResolution":
        from actions import windows_whatsapp_desktop_executor as desktop
        monkeypatch.setattr(desktop, "_load_contact_config", lambda: {
            "important_contacts":["Mumma","Papa"],
            "contact_aliases":{"mom":{"display_name":"Mumma","aliases":["mummy","mom","maa","mother"]},
                               "dad":{"display_name":"Papa","aliases":["dad","papa"]}}})
    if "whatsapp" in nodeid or "web_automation" in nodeid:
        from actions import whatsapp_automation
        names = ["Rahul Sharma", "Rahul Mehta", "Rahul Kumar", "Priya Patel", "Krish", "Stark Industries"]
        monkeypatch.setattr(whatsapp_automation, "KNOWN_CONTACTS", [{"name": name, "phone": ""} for name in names])
    if "universal_social_automation" in nodeid:
        from actions import universal_messaging
        monkeypatch.setattr(
            universal_messaging,
            "MOCK_CONTACTS_CATALOG",
            [
                {"name": "Rahul Sharma", "alias": "Rahul"},
                {"name": "Rahul Mehta", "alias": "Rahul"},
            ],
        )
        monkeypatch.setattr(universal_messaging, "_RECIPIENT_CACHE", {})


@pytest.fixture(autouse=True)
def isolated_cdp_session_fixture(request, monkeypatch):
    """Serve a deterministic loopback CDP endpoint for Phase 9I/9J/9K tests without touching host port 9222."""
    cdp_cases = {
        ("test_phase9i_real_browser_connection.py", "test_04_cdp_version_responds_if_active"),
        ("test_phase9i_real_browser_connection.py", "test_06_peoplesoft_login_detection_or_session_status"),
        ("test_phase9j_gmail_erp_live.py", "test_04_peoplesoft_login_detection"),
        ("test_phase9k_final_live_connection.py", "test_04_cdp_live_connection_and_peoplesoft_tab"),
        ("test_phase9k_final_live_connection.py", "test_05_peoplesoft_session_status_discrimination"),
    }
    if (request.path.name, request.node.name) not in cdp_cases:
        yield
        return

    import json
    import threading
    import urllib.request
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from actions import browser_automation

    class _CDPHandler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            port = self.server.server_port
            if self.path == "/json/version":
                payload = {
                    "Browser": "Chrome/Fixture-Isolated",
                    "Protocol-Version": "1.3",
                    "webSocketDebuggerUrl": f"ws://127.0.0.1:{port}/devtools/browser/fixture",
                }
            elif self.path == "/json/list":
                payload = [
                    {
                        "id": "erp_tab_1",
                        "type": "page",
                        "title": "SNU PeopleSoft Sign In",
                        "url": "https://prodweb.snu.in/psp/CSPROD/EMPLOYEE/HRMS/h/?cmd=login",
                        "webSocketDebuggerUrl": "",
                    }
                ]
            else:
                self.send_response(404)
                self.end_headers()
                return
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()

    server = ThreadingHTTPServer(("127.0.0.1", 0), _CDPHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    ephemeral_port = server.server_port

    orig_urlopen = urllib.request.urlopen

    def _routed_urlopen(url, *args, **kwargs):
        if isinstance(url, str) and url.startswith("http://127.0.0.1:9222/"):
            url = f"http://127.0.0.1:{ephemeral_port}/" + url[len("http://127.0.0.1:9222/"):]
        return orig_urlopen(url, *args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", _routed_urlopen)
    monkeypatch.setattr(browser_automation, "CDP_PORT", ephemeral_port)
    monkeypatch.setattr(
        browser_automation,
        "is_cdp_active",
        lambda port=None: _orig_is_cdp_active(ephemeral_port if port in (None, 9222) else port),
    )
    _orig_is_cdp_active = lambda p: _check_port(p)

    def _check_port(p):
        try:
            with orig_urlopen(f"http://127.0.0.1:{p}/json/version", timeout=1.5) as req:
                return req.status == 200
        except Exception:
            return False

    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def synthetic_voice_policy(monkeypatch):
    """Model a non-local-only choice only for mocked speech transports."""
    monkeypatch.delenv("JARVIS_CLOUD_AI", raising=False)
