# actions/windows_system_controller.py
# Unified Generic Windows System Controller for JARVIS
# Integrates application, file, process, service, system telemetry, power, and web search capabilities.

import os
import sys
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger("JARVIS.WindowsSystemController")

def is_admin() -> bool:
    """Checks whether current process possesses Windows Administrator privileges."""
    try:
        import ctypes
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False

def execute_system_capability(capability: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """
    Unified entry point mapping typed system capabilities to underlying module executors.
    Returns structured result:
    {"success": bool, "action": str, "target": str, "elevated": bool, "exit_code": int, "stdout": str, "stderr": str, "verification": str, "correlation_id": str}
    """
    cap = capability.lower().strip()
    args = args or {}
    logger.info("[WindowsSystemController] Executing capability %s", cap)

    # Honest Windows Privilege Check
    req_elevated = bool(args.get("elevated", False))
    if req_elevated and not is_admin():
        logger.warning("[WindowsSystemController] Elevated operation requested but Admin=False.")
        return {
            "success": False,
            "action": cap,
            "target": str(args.get("target", "system")),
            "elevated": False,
            "exit_code": 1,
            "stdout": "",
            "stderr": "Administrator privileges required. Current process Admin status is False.",
            "verification": "FAIL_PRIVILEGE_REQUIRED",
            "correlation_id": args.get("correlation_id", "")
        }

    # =========================================================
    # 1. APPLICATION CONTROL
    # =========================================================
    if cap in ["open_application", "open_app", "launch_app", "open_new_window"]:
        app_name = args.get("app_name") or args.get("target") or args.get("app", "")
        from actions.open_app import open_app
        req_act = "OPEN_NEW_WINDOW" if cap == "open_new_window" else str(args.get("action") or "OPEN")
        res = open_app(app_name, action=req_act)
        return {
            **res,
            "success": bool(res.get("success", False) and res.get("verified", False)),
            "verified": bool(res.get("verified", False)),
            "action": cap,
            "target": app_name,
            "elevated": False,
            "exit_code": 0 if (res.get("success") and res.get("verified")) else 1,
            "stdout": res.get("message", ""),
            "stderr": res.get("error", ""),
            "verification": "PASS" if res.get("verified") else "FAIL",
            "correlation_id": args.get("correlation_id", "")
        }

    elif cap == "notepad_write":
        from actions import windows_window_controller as _wwc
        text_val = str(args.get("text") or args.get("content") or "")
        n_intent = str(args.get("normalized_intent") or args.get("intent") or "NOTEPAD_WRITE")
        preserve = bool(args.get("preserve_existing_docs", True))
        txt_gen = bool(args.get("text_generated", True))
        w_res = _wwc.write_text_in_notepad(
            text_val,
            normalized_intent=n_intent,
            preserve_existing_docs=preserve,
            text_generated=txt_gen,
        )
        return {
            **w_res,
            "action": "notepad_write",
            "target": "Notepad",
            "verification": "PASS" if w_res.get("verified") else "FAIL",
            "correlation_id": args.get("correlation_id", ""),
        }

    elif cap in ["close_application", "close_app", "stop_app"]:
        app_name = args.get("app_name") or args.get("target") or args.get("app", "")
        from actions.windows_window_controller import control_application_window, find_usable_app_windows
        norm_i = str(args.get("intent") or "CLOSE_APPLICATION")
        if app_name and find_usable_app_windows(app_name):
            w_res = control_application_window("CLOSE", app_name, normalized_intent=norm_i, tool_dispatched="windows_system_controller")
            return {
                **w_res,
                "action": "close_application",
                "target": app_name,
                "elevated": False,
                "exit_code": 0 if w_res.get("verified") else 1,
                "stdout": w_res.get("message", ""),
                "stderr": "" if w_res.get("verified") else w_res.get("message", ""),
                "verification": "PASS" if w_res.get("verified") else "FAIL",
                "correlation_id": args.get("correlation_id", ""),
            }
        from actions.computer_settings import computer_settings
        res = computer_settings({"action": "close_app", "value": app_name})
        if isinstance(res,str):
            res = {"success":res.startswith("Closed "), "message":res}
        return {
            "success": res.get("success", False),
            "verified": bool(res.get("success", False)),
            "action": "close_application",
            "target": app_name,
            "elevated": False,
            "exit_code": 0 if res.get("success") else 1,
            "stdout": res.get("message", ""),
            "stderr": res.get("error", ""),
            "verification": "PASS" if res.get("success") else "FAIL",
            "correlation_id": args.get("correlation_id", "")
        }

    elif cap == "show_desktop":
        from actions.computer_settings import computer_settings
        res = computer_settings({"action": "show_desktop"})
        msg = res if isinstance(res, str) else str((res or {}).get("message") or "Desktop show command executed.")
        ok = res.get("success", True) if isinstance(res, dict) else not msg.lower().startswith("fail")
        return {
            "success": bool(ok),
            "verified": bool(ok),
            "action": "show_desktop",
            "target": "Desktop",
            "message": msg,
            "stdout": msg,
            "verification": "PASS" if ok else "FAIL",
            "correlation_id": args.get("correlation_id", ""),
        }

    elif cap in [
        "focus_window", "foreground_window", "activate_window", "focus_app",
        "minimize_window", "minimize_app", "maximize_window", "maximize_app",
        "restore_window", "restore_app", "close_window", "switch_window",
        "get_active_window", "open_explorer",
    ]:
        try:
            if cap == "open_explorer":
                folder = str(args.get("path") or args.get("folder") or "").strip()
                target_exp = "explorer"
                if folder:
                    from actions.file_controller import _guard_path
                    safe_dir = _guard_path(folder)
                    if not safe_dir.exists():
                        return {"success": False, "verified": False, "action": cap, "target": str(safe_dir), "stdout": f"Folder '{safe_dir}' does not exist.", "verification": "FAIL"}
                    if safe_dir.name.lower() in {"downloads", "documents"}:
                        target_exp = safe_dir.name.lower()
                from actions.windows_window_controller import control_application_window
                return control_application_window("OPEN", target_exp, normalized_intent="WINDOW_CONTROL", tool_dispatched="windows_system_controller")
            if cap == "get_active_window":
                import pygetwindow as gw
                win = gw.getActiveWindow()
                title = win.title if win else "Desktop"
                return {"success": True, "verified": True, "action": cap, "target": title, "stdout": f"Active window: '{title}'", "verification": "PASS"}

            from actions.windows_window_controller import control_application_window
            app_name = str(args.get("app_name") or args.get("target") or "").strip()
            action_map = {
                "focus_window": "FOCUS",
                "foreground_window": "FOCUS",
                "activate_window": "ACTIVATE",
                "focus_app": "FOCUS",
                "minimize_window": "MINIMIZE",
                "minimize_app": "MINIMIZE",
                "maximize_window": "MAXIMIZE",
                "maximize_app": "MAXIMIZE",
                "restore_window": "RESTORE",
                "restore_app": "RESTORE",
                "close_window": "CLOSE",
                "switch_window": "SWITCH",
            }
            w_res = control_application_window(
                action_map[cap],
                app_name,
                normalized_intent=str(args.get("intent") or "WINDOW_CONTROL"),
                tool_dispatched="windows_system_controller",
            )
            return {
                **w_res,
                "action": cap,
                "target": w_res.get("app") or app_name or "window",
                "stdout": w_res.get("message", ""),
                "verification": "PASS" if w_res.get("verified") else "UNVERIFIED",
                "correlation_id": args.get("correlation_id", ""),
            }
        except Exception as e:
            return {"success": False, "verified": False, "action": cap, "target": "window", "stderr": str(e), "verification": "FAIL"}

    elif cap in ["read_clipboard", "get_clipboard", "write_clipboard", "set_clipboard"]:
        try:
            import pyperclip
            if cap in ["read_clipboard", "get_clipboard"]:
                content = pyperclip.paste()
                return {"success": True, "action": cap, "target": "clipboard", "stdout": content, "verification": "PASS"}
            else:
                text = args.get("text") or args.get("content", "")
                pyperclip.copy(text)
                return {"success": True, "action": cap, "target": "clipboard", "stdout": f"Copied '{text[:30]}' to clipboard.", "verification": "PASS"}
        except Exception as e:
            return {"success": False, "action": cap, "target": "clipboard", "stderr": str(e), "verification": "FAIL"}

    # =========================================================
    # 2. PROCESS CONTROL
    # =========================================================
    elif cap in ["list_processes", "get_process_info", "process_info"]:
        filter_name = args.get("filter_name") or args.get("query", "")
        from actions.system_telemetry import process_info
        res = process_info({"action": "list", "filter": filter_name})
        return {
            "success": res.get("success", True),
            "action": "list_processes",
            "target": filter_name or "all",
            "elevated": False,
            "exit_code": 0,
            "stdout": str(res.get("data", res.get("message", ""))),
            "stderr": "",
            "verification": "PASS",
            "correlation_id": args.get("correlation_id", "")
        }

    elif cap in ["terminate_process", "kill_process", "stop_process"]:
        target = args.get("process_name") or args.get("target") or args.get("pid", "")
        elevated = args.get("elevated", False)
        from actions.computer_settings import computer_settings
        res = computer_settings({"action": "close_app", "value": target})
        if isinstance(res,str):
            res = {"success":res.startswith("Closed "), "message":res}
        return {
            "success": res.get("success", False),
            "action": "terminate_process",
            "target": str(target),
            "elevated": elevated,
            "exit_code": 0 if res.get("success") else 1,
            "stdout": res.get("message", ""),
            "stderr": res.get("error", ""),
            "verification": "PASS" if res.get("success") else "FAIL",
            "correlation_id": args.get("correlation_id", "")
        }

    # =========================================================
    # 3. FILESYSTEM OPERATIONS
    # =========================================================
    elif cap in {"create_file","write_file","append_file","read_file","delete_file",
                 "delete_directory","remove_file","create_directory","mkdir","create_folder",
                 "rename_file","move_file","copy_file","search_files","find_file"}:
        from actions import file_controller as files
        from core.operator_actions import allowed
        from pathlib import Path
        try:
            if not allowed("file_controller"):
                raise PermissionError("File controls disabled.")
            raw = args.get("source") or args.get("path") or args.get("directory") or args.get("target")
            if not raw:
                raise ValueError("Exact path required.")
            source = files._resolve_path(str(raw))
            search = cap in {"search_files","find_file"}
            if args.get("name") and not search:
                leaf = args["name"]
                if Path(leaf).name != leaf or leaf in {".",".."} or ":" in leaf:
                    raise ValueError("Expected a single file name.")
                source = source / leaf
            if source.is_symlink() or source.is_junction():
                raise ValueError("Select the original path.")
            source = files._guard_path(source)
            destination = args.get("destination") or args.get("new_name") or args.get("target")
            action = {"remove_file":"delete_file","mkdir":"create_directory"}.get(cap,cap)
            params = dict(args,action=action,path=str(source),name="")
            dest = source
            if search:
                params["query"] = args.get("query") or args.get("name","")
            elif cap in {"rename_file","move_file","copy_file"}:
                if not destination:
                    raise ValueError("Destination required.")
                params.update(destination=destination,new_name=destination)
                dest = files._guard_path(source.parent/destination if cap=="rename_file" else files._resolve_path(destination))
                if cap!="rename_file" and dest.is_dir():
                    dest = files._guard_path(dest/source.name)
            text = files.file_controller(params)
            if search:
                ok = text.startswith(("Found ","No "))
            elif cap=="read_file":
                ok = source.is_file() and not text.startswith("Could not read file:")
            elif action in {"delete_file","delete_directory"}:
                ok = text.startswith("Moved to Recycle Bin:") and not source.exists()
            else:
                ok = text.startswith(("File created:","Folder created:","Written to:","Appended to:","Renamed:","Moved:","Copied:")) and dest.exists()
                if cap in {"rename_file","move_file"}:
                    ok = ok and not source.exists()
            return dict(success=ok,verified=ok,action=cap,target=str(dest),stdout=text if ok else "",
                        stderr="" if ok else text,verification="PASS" if ok else "FAIL",exit_code=0 if ok else 1,
                        correlation_id=args.get("correlation_id",""),elevated=False)
        except (ValueError,OSError,TypeError) as exc:
            return dict(success=False,verified=False,action=cap,verification="FAIL",stderr=str(exc),exit_code=1)

    # =========================================================
    # 4. SYSTEM TELEMETRY & INFO
    # =========================================================
    elif cap in ["get_system_info", "system_info", "cpu_info", "ram_info", "memory_info"]:
        from actions.system_telemetry import system_info
        res = system_info({})
        ok = bool(res.get("success", True))
        return {
            "success": ok,
            "action": cap,
            "target": "system",
            "elevated": False,
            "exit_code": 0 if ok else 1,
            "stdout": str(res.get("data", res.get("message", ""))),
            "stderr": "" if ok else str(res.get("error", res.get("message", ""))),
            "verification": "PASS" if ok else "FAIL",
            "correlation_id": args.get("correlation_id", "")
        }

    elif cap in ["get_disk_info", "disk_info"]:
        from actions.system_telemetry import disk_info
        res = disk_info({})
        ok = bool(res.get("success", True))
        return {
            "success": ok,
            "action": cap,
            "target": "disks",
            "elevated": False,
            "exit_code": 0 if ok else 1,
            "stdout": str(res.get("data", res.get("message", ""))),
            "stderr": "" if ok else str(res.get("error", res.get("message", ""))),
            "verification": "PASS" if ok else "FAIL",
            "correlation_id": args.get("correlation_id", "")
        }

    elif cap in ["get_network_info", "network_info"]:
        from actions.system_telemetry import network_info
        res = network_info({})
        ok = bool(res.get("success", True))
        return {
            "success": ok,
            "action": cap,
            "target": "network",
            "elevated": False,
            "exit_code": 0 if ok else 1,
            "stdout": str(res.get("data", res.get("message", ""))),
            "stderr": "" if ok else str(res.get("error", res.get("message", ""))),
            "verification": "PASS" if ok else "FAIL",
            "correlation_id": args.get("correlation_id", "")
        }

    elif cap in ["get_battery_info", "battery_info"]:
        from actions.system_telemetry import battery_info
        res = battery_info({})
        ok = bool(res.get("success", True))
        return {
            "success": ok,
            "action": cap,
            "target": "battery",
            "elevated": False,
            "exit_code": 0 if ok else 1,
            "stdout": str(res.get("data", res.get("message", ""))),
            "stderr": "" if ok else str(res.get("error", res.get("message", ""))),
            "verification": "PASS" if ok else "FAIL",
            "correlation_id": args.get("correlation_id", "")
        }

    # =========================================================
    # 5. SCRIPT EXECUTION & SERVICES
    # =========================================================
    elif cap in ["run_script", "execute_script"]:
        from actions.script_executor import run_script
        path = args.get("file_path") or args.get("path") or args.get("target", "")
        cmd_args = args.get("args", "")
        timeout = int(args.get("timeout", 30))
        elevated = args.get("elevated", False)
        return run_script(path, args=cmd_args, timeout=timeout, elevated=elevated, correlation_id=args.get("correlation_id"))

    elif cap in ["create_script"]:
        from actions.script_executor import create_script
        content = args.get("content", "")
        stype = args.get("script_type") or args.get("type", "bat")
        name = args.get("filename") or args.get("name")
        target_dir = args.get("directory") or args.get("path")
        return create_script(content, stype, filename=name, target_dir=target_dir)

    elif cap in ["windows_services", "list_services", "get_service_status", "start_service", "stop_service", "restart_service"]:
        from actions.windows_services import list_services, get_service_status, start_service, stop_service, restart_service
        sub_act = args.get("action", cap)
        service_name = args.get("service_name") or args.get("target", "")
        if sub_act == "list_services" or cap == "list_services":
            slist = list_services(filter_name=service_name)
            return {"success": True, "action": "list_services", "target": service_name or "all", "stdout": str(slist), "exit_code": 0, "verification": "PASS"}
        elif sub_act == "get_service_status" or cap == "get_service_status":
            sres = get_service_status(service_name)
            ok = bool(sres.get("success", False))
            return {"success": ok, "action": "get_service_status", "target": service_name, "stdout": str(sres), "exit_code": 0 if ok else 1, "verification": "PASS" if ok else "FAIL"}
        elif sub_act == "start_service" or cap == "start_service":
            sres = start_service(service_name, elevated=args.get("elevated", False))
            ok = bool(sres.get("success", False))
            return {"success": ok, "action": "start_service", "target": service_name, "stdout": str(sres), "exit_code": 0 if ok else 1, "verification": "PASS" if ok else "FAIL"}
        elif sub_act == "stop_service" or cap == "stop_service":
            sres = stop_service(service_name, elevated=args.get("elevated", False))
            ok = bool(sres.get("success", False))
            return {"success": ok, "action": "stop_service", "target": service_name, "stdout": str(sres), "exit_code": 0 if ok else 1, "verification": "PASS" if ok else "FAIL"}
        elif sub_act == "restart_service" or cap == "restart_service":
            sres = restart_service(service_name, elevated=args.get("elevated", False))
            ok = bool(sres.get("success", False))
            return {"success": ok, "action": "restart_service", "target": service_name, "stdout": str(sres), "exit_code": 0 if ok else 1, "verification": "PASS" if ok else "FAIL"}

    # =========================================================
    # 6. POWER & WEB SEARCH
    # =========================================================
    elif cap in ['shutdown', 'restart']:
        if args.get('confirmed') is not True:
            return {'success': False, 'verified': False, 'requires_confirmation': True,
                    'status': 'CONFIRMATION_REQUIRED', 'message': 'Pehle chat ya voice par power request confirm karo.'}
        from actions.computer_settings import restart_computer, shutdown_computer
        return (restart_computer if cap == 'restart' else shutdown_computer)()

    elif cap in ["sleep", "lock"]:
        from actions.computer_control import computer_control
        res = computer_control({"action": cap})
        return {
            "success": res.get("success", False),
            "action": cap,
            "target": "system",
            "elevated": False,
            "exit_code": 0 if res.get("success") else 1,
            "stdout": res.get("message", ""),
            "stderr": res.get("error", ""),
            "verification": "PASS" if res.get("success") else "FAIL",
            "correlation_id": args.get("correlation_id", "")
        }

    elif cap in ["web_search", "google_search"]:
        query = args.get("query") or args.get("target", "")
        from actions.web_search import web_search
        res = web_search({"query": query})
        ok = bool(res.get("success", True)) if isinstance(res, dict) else bool(res)
        return {
            "success": ok,
            "action": "web_search",
            "target": query,
            "elevated": False,
            "exit_code": 0 if ok else 1,
            "stdout": str(res),
            "stderr": "" if ok else str(res.get("error", "")) if isinstance(res, dict) else "",
            "verification": "PASS" if ok else "FAIL",
            "correlation_id": args.get("correlation_id", "")
        }

    return {
        "success": False,
        "action": cap,
        "target": "unknown",
        "elevated": False,
        "exit_code": -1,
        "stdout": "",
        "stderr": f"Capability '{cap}' not supported by WindowsSystemController.",
        "verification": "FAILED (Unknown capability)",
        "correlation_id": args.get("correlation_id", "")
    }


def windows_system_controller(parameters: Optional[Dict[str, Any]] = None, player: Any = None, **kwargs: Any) -> Any:
    """
    Unified Windows system, desktop, window, startup, input, and settings controller.
    Accepts either `(capability, args)` or flat `(action, description, value, target, text, ...)`.
    """
    params = dict(parameters) if isinstance(parameters, dict) else {}
    for k, v in kwargs.items():
        if k not in ("speak", "player", "response", "session_memory") and k not in params:
            params[k] = v

    cap = str(params.get("capability") or "").strip()
    args = dict(params.get("args") or {}) if isinstance(params.get("args"), dict) else {}
    if cap:
        for k, v in params.items():
            if k not in ("capability", "args") and k not in args:
                args[k] = v
        if cap == "open_explorer" and not args.get("path") and not args.get("folder"):
            from actions.file_controller import _allowed_roots
            args["path"] = str(_allowed_roots()[0])
        if cap == "startup":
            from actions.windows_startup import windows_startup
            res = windows_startup(action=str(args.get("action") or "status"))
            if isinstance(res, dict) and "message" not in res and res.get("result"):
                res["message"] = res["result"]
            return res
        return execute_system_capability(cap, args)

    action = str(params.get("action") or "").lower().strip()
    description = str(params.get("description") or "").strip()
    if not action and params.get("query") and any(w in str(params["query"]).lower() for w in ("startup",)):
        q = str(params["query"]).lower()
        action = "startup_enable" if "enable" in q else ("startup_disable" if "disable" in q else "startup_status")

    # 1. Windows Startup consolidation
    if action in ("startup_enable", "startup_disable", "startup_status", "enable_startup", "disable_startup", "startup"):
        from actions.windows_startup import windows_startup
        sub = "enable" if "enable" in action else ("disable" if "disable" in action else str(params.get("value") or "status"))
        res = windows_startup(action=sub)
        if isinstance(res, dict) and "message" not in res and res.get("result"):
            res["message"] = res["result"]
        return res

    # 2. Desktop wallpaper & clean consolidation
    if action in ("wallpaper", "wallpaper_url", "current_wallpaper", "organize_desktop", "clean_desktop", "desktop_list", "desktop_stats", "desktop_task", "organize", "clean"):
        from actions.desktop import desktop_control
        mapped = action.replace("desktop_", "").replace("_desktop", "")
        return desktop_control({**params, "action": mapped}, player=player)

    # 3. Direct input / GUI control consolidation
    if action in (
        "type", "smart_type", "click", "left_click", "double_click", "right_click",
        "move", "drag", "hotkey", "press", "key", "scroll", "copy", "paste",
        "screenshot", "wait", "clear_field", "screen_find", "screen_click",
        "random_data", "user_data", "sleep", "lock",
    ):
        from actions.computer_control import computer_control
        return computer_control(params, player=player)

    # 4. System capability mappings
    if action in (
        "focus_window", "foreground_window", "activate_window", "focus_app",
        "minimize_window", "minimize_app", "maximize_window", "maximize_app",
        "restore_window", "restore_app", "close_window", "switch_window",
        "get_active_window", "open_explorer", "open_new_window", "show_desktop",
        "list_processes", "terminate_process", "kill_process", "open_application",
        "close_application", "close_app", "stop_app", "notepad_write",
    ):
        fwd = dict(params)
        if not fwd.get("app_name") and fwd.get("target"):
            fwd["app_name"] = fwd["target"]
        return execute_system_capability(action, fwd)

    if action in ("install_app", "uninstall_app"):
        from core.operator_actions import package
        pkg_name = str(params.get("target") or params.get("app_name") or params.get("value") or "").strip()
        return package("uninstall" if action == "uninstall_app" else "install", pkg_name)

    # 5. Computer settings consolidation (volume, brightness, close_app, shutdown, restart, wifi, dark mode, etc.)
    from actions.computer_settings import computer_settings
    return computer_settings(params, player=player)
