"""actions/windows_window_controller.py
Unified, postcondition-verified Windows Application & Window Lifecycle Controller.

Supports all nine window lifecycle actions without duplicating registry tools:
    OPEN, ACTIVATE, FOCUS, RESTORE, MINIMIZE, MAXIMIZE, CLOSE, SWITCH, OPEN_NEW_WINDOW
and verified visible text insertion in Notepad (`write_text_in_notepad`).

Never reports success merely from launching a process or finding a title substring:
verifies process identity, usable top-level HWND state, and OS foreground/iconic/
maximized/closed postconditions honestly.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import logging
import os
import platform
import subprocess
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

logger = logging.getLogger("JARVIS.WindowsWindowController")

try:
    import psutil
    _HAS_PSUTIL = True
except ImportError:
    _HAS_PSUTIL = False

SW_SHOWMAXIMIZED = 3
SW_SHOW = 5
SW_MINIMIZE = 6
SW_RESTORE = 9
GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
DWMWA_CLOAKED = 14
WM_CLOSE = 0x0010
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E

_BROWSER_SHELL_CLASSES = {"Chrome_WidgetWin_1", "ApplicationFrameWindow", "MozillaWindowClass"}
_EXPLORER_WINDOW_CLASSES = {"CabinetWClass", "ExploreWClass"}
_TOOL_CLASSES_EXCLUDE = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"}

_DEFAULT_APP_PROCESSES: Dict[str, Tuple[str, ...]] = {
    "chrome": ("chrome.exe",),
    "google chrome": ("chrome.exe",),
    "notepad": ("notepad.exe",),
    "calculator": ("calculatorapp.exe", "calculator.exe", "win32calc.exe", "applicationframehost.exe"),
    "calc": ("calculatorapp.exe", "calculator.exe", "win32calc.exe", "applicationframehost.exe"),
    "explorer": ("explorer.exe",),
    "file explorer": ("explorer.exe",),
    "downloads": ("explorer.exe",),
    "edge": ("msedge.exe",),
    "ms edge": ("msedge.exe",),
    "spotify": ("spotify.exe",),
    "whatsapp": ("whatsapp.root.exe", "whatsapp.exe", "whatsappdesktop.exe", "applicationframehost.exe"),
    "discord": ("discord.exe",),
    "settings": ("systemsettings.exe", "applicationframehost.exe"),
    "vs code": ("code.exe",),
    "vscode": ("code.exe",),
}


_DEFAULT_DISPLAY_NAMES: Dict[str, str] = {
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "notepad": "Notepad",
    "calculator": "Calculator",
    "calc": "Calculator",
    "explorer": "File Explorer",
    "file explorer": "File Explorer",
    "downloads": "Downloads",
    "edge": "Microsoft Edge",
    "ms edge": "Microsoft Edge",
    "spotify": "Spotify",
    "whatsapp": "WhatsApp",
    "discord": "Discord",
    "settings": "Settings",
    "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
}


def build_action_receipt(
    *,
    requested_action: str,
    normalized_intent: str,
    target_application: str,
    tool_dispatched: str,
    execution_success: bool,
    verification_success: bool,
    identity_verified: Optional[bool] = None,
    target_process_id: Optional[int] = None,
    target_window_handle: Optional[int] = None,
    foreground_window_handle: Optional[int] = None,
    observed_window_state: str = "unknown",
    elapsed_ms: float = 0.0,
    failure_reason: Optional[str] = None,
    failure_code: Optional[str] = None,
) -> Dict[str, Any]:
    exec_ok = bool(execution_success)
    post_ok = bool(verification_success)
    id_ok = post_ok if identity_verified is None else bool(identity_verified)
    code = failure_code
    if not code and failure_reason:
        code = "TARGET_NOT_FOUND" if failure_reason in {"window_not_found", "application_not_found", "TARGET_NOT_FOUND"} else str(failure_reason).upper()
    return {
        "requested_action": requested_action,
        "requested_intent": normalized_intent,
        "normalized_intent": normalized_intent,
        "requested_target": target_application,
        "target_application": target_application,
        "dispatched_tool": tool_dispatched,
        "tool_dispatched": tool_dispatched,
        "tool_action": requested_action,
        "execution_success": exec_ok,
        "verification_success": post_ok,
        "EXECUTION_SUCCESS": exec_ok,
        "TARGET_IDENTITY_VERIFIED": id_ok,
        "REQUESTED_POSTCONDITION_VERIFIED": post_ok,
        "target_identity_verified": id_ok,
        "requested_postcondition_verified": post_ok,
        "failure_code": code,
        "target_process_id": target_process_id,
        "actual_window_handle": target_window_handle,
        "target_window_handle": target_window_handle,
        "foreground_window_handle": foreground_window_handle,
        "observed_application_state": observed_window_state,
        "observed_window_state": observed_window_state,
        "elapsed_ms": round(float(elapsed_ms), 2),
        "failure_reason": failure_reason,
    }


def _u32():
    return ctypes.windll.user32


def _k32():
    return ctypes.windll.kernel32


def _is_window_cloaked(hwnd: int) -> bool:
    try:
        dwmapi = ctypes.windll.dwmapi
        cloaked = wt.DWORD(0)
        res = dwmapi.DwmGetWindowAttribute(
            wt.HWND(hwnd),
            wt.DWORD(DWMWA_CLOAKED),
            ctypes.byref(cloaked),
            ctypes.sizeof(cloaked),
        )
        return res == 0 and cloaked.value != 0
    except Exception:
        return False


def _window_title(hwnd: int) -> str:
    try:
        u32 = _u32()
        ln = u32.GetWindowTextLengthW(hwnd)
        if ln <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(ln + 1)
        u32.GetWindowTextW(hwnd, buf, ln + 1)
        return buf.value.strip()
    except Exception:
        return ""


def _window_class(hwnd: int) -> str:
    try:
        buf = ctypes.create_unicode_buffer(256)
        _u32().GetClassNameW(hwnd, buf, 256)
        return buf.value.strip()
    except Exception:
        return ""


def _window_rect(hwnd: int) -> Tuple[int, int, int, int]:
    try:
        r = wt.RECT()
        if _u32().GetWindowRect(hwnd, ctypes.byref(r)):
            return int(r.left), int(r.top), int(r.right), int(r.bottom)
    except Exception:
        pass
    return 0, 0, 0, 0


def _window_pid(hwnd: int) -> int:
    try:
        pid = wt.DWORD(0)
        _u32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return 0


def _window_placement_cmd(hwnd: int) -> int:
    try:
        class WINDOWPLACEMENT(ctypes.Structure):
            _fields_ = [
                ("length", wt.UINT),
                ("flags", wt.UINT),
                ("showCmd", wt.UINT),
                ("ptMinPosition", wt.POINT),
                ("ptMaxPosition", wt.POINT),
                ("rcNormalPosition", wt.RECT),
            ]

        wp = WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(WINDOWPLACEMENT)
        if _u32().GetWindowPlacement(hwnd, ctypes.byref(wp)):
            return int(wp.showCmd)
    except Exception:
        pass
    return 0


def observe_window_state(hwnd: Optional[int]) -> str:
    if platform.system() != "Windows" or not hwnd:
        return "not_found"
    try:
        u32 = _u32()
        if not u32.IsWindow(hwnd):
            return "closed"
        if u32.IsIconic(hwnd):
            return "minimized"
        if not u32.IsWindowVisible(hwnd):
            return "hidden"
        fg = int(u32.GetForegroundWindow() or 0)
        if _window_placement_cmd(hwnd) == SW_SHOWMAXIMIZED:
            return "foreground_maximized" if fg == hwnd else "maximized_background"
        return "foreground" if fg == hwnd else "visible_background"
    except Exception:
        return "unknown"


def _resolve_target_specs(target: str) -> Tuple[str, Set[str], List[str], Optional[Any]]:
    key = (target or "").strip().lower()
    descriptor = None
    proc_names: Set[str] = set(_DEFAULT_APP_PROCESSES.get(key, ()))
    title_hints: List[str] = [key] if key else []
    display = _DEFAULT_DISPLAY_NAMES.get(key, target.strip())

    # Fast path for built-in Windows/core apps so cold catalog discovery (~3.5s) does not stall Notepad/Chrome/Calc
    if key in _DEFAULT_APP_PROCESSES:
        return display, proc_names, title_hints, None

    try:
        from actions.universal_app_resolver import default_app_resolver
        descriptor = default_app_resolver.resolve_application(target)
        if descriptor:
            display = descriptor.display_name
            for p in descriptor.process_names or []:
                norm = os.path.basename(str(p)).lower()
                if norm:
                    proc_names.add(norm if norm.endswith(".exe") else f"{norm}.exe")
            for pat in getattr(descriptor, "window_title_patterns", None) or []:
                title_hints.append(str(pat).lower())
            if getattr(descriptor, "launch_type", "") in {"PACKAGED_APP", "SHELL_APP", "URI_APP"}:
                proc_names.add("applicationframehost.exe")
    except Exception:
        pass

    try:
        from actions.app_registry import resolve_app
        entry = resolve_app(target)
        if entry and entry.get("web_url") is not None or descriptor:
            if not descriptor:
                display = entry.get("name", display)
            for p in entry.get("process_names", []) or entry.get("executables", []):
                base = os.path.basename(str(p)).lower()
                if base:
                    proc_names.add(base if base.endswith(".exe") else f"{base}.exe")
    except Exception:
        pass

    if not proc_names and key:
        proc_names.add(f"{key.replace(' ', '')}.exe")
    return display or target, proc_names, title_hints, descriptor


def find_usable_app_windows(target: str, *, include_jarvis: bool = False) -> List[Dict[str, Any]]:
    """Enumerate usable visible/minimized top-level windows matching the real app identity."""
    if platform.system() != "Windows" or not _HAS_PSUTIL:
        return []

    display, proc_names, title_hints, _desc = _resolve_target_specs(target)
    key_norm = (target or "").strip().lower()
    is_explorer_target = key_norm in {"explorer", "file explorer", "downloads", "documents", "desktop folder"}

    pid_map: Dict[int, str] = {}
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if pname and pname in proc_names:
                pid_map[int(proc.info["pid"])] = pname
        except Exception:
            continue

    u32 = _u32()
    try:
        fg_hwnd = int(u32.GetForegroundWindow() or 0)
    except RuntimeError as exc:
        if "PHASE1_ADAPTER_UNCONFIGURED" in str(exc):
            return []
        raise
    self_pid = os.getpid()
    matches: List[Dict[str, Any]] = []

    def _collect(hwnd: int, _lp: int) -> bool:
        try:
            if not u32.IsWindowVisible(hwnd):
                return True
            if u32.GetWindow(hwnd, GW_OWNER):
                return True
            ex_style = int(u32.GetWindowLongW(hwnd, GWL_EXSTYLE) or 0)
            if ex_style & WS_EX_TOOLWINDOW:
                return True
            cls = _window_class(hwnd)
            if cls in _TOOL_CLASSES_EXCLUDE:
                return True
            pid = _window_pid(hwnd)
            if not include_jarvis and pid == self_pid:
                return True
            if _is_window_cloaked(hwnd):
                return True
            title = _window_title(hwnd)
            if not title:
                return True
            if not include_jarvis and "j.a.r.v.i.s" in title.lower():
                return True
            if is_explorer_target and cls not in _EXPLORER_WINDOW_CLASSES:
                return True

            pname = pid_map.get(pid, "")
            title_low = title.lower()
            uwp_title_match = any(h and (h in title_low) for h in ([display.lower()] + title_hints))
            if not pname:
                return True
            if pname == "applicationframehost.exe" and not uwp_title_match:
                return True

            iconic = bool(u32.IsIconic(hwnd))
            l, t, r, b = _window_rect(hwnd)
            w, h = r - l, b - t
            if not iconic and (w < 80 or h < 60):
                return True

            matches.append({
                "hwnd": int(hwnd),
                "pid": pid,
                "process_name": pname,
                "class_name": cls,
                "title": title,
                "iconic": iconic,
                "foreground": int(hwnd) == fg_hwnd,
                "area": max(0, w * h),
            })
        except Exception:
            pass
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    if pid_map:
        try:
            u32.EnumWindows(WNDENUMPROC(_collect), 0)
        except RuntimeError as exc:
            if "PHASE1_ADAPTER_UNCONFIGURED" in str(exc):
                return []
            raise

    matches.sort(key=lambda item: (item["foreground"], not item["iconic"], item["area"]), reverse=True)
    return matches


def activate_hwnd(hwnd: int, *, wait_s: float = 0.45) -> Tuple[bool, str, Optional[int]]:
    """Restore if minimized and cooperatively request Windows foreground activation."""
    if platform.system() != "Windows" or not hwnd:
        return False, "not_found", None
    u32 = _u32()
    k32 = _k32()
    if not u32.IsWindow(hwnd):
        return False, "closed", None

    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.08)
    elif not u32.IsWindowVisible(hwnd):
        u32.ShowWindow(hwnd, SW_SHOW)

    fg = int(u32.GetForegroundWindow() or 0)
    if fg != hwnd:
        fg_tid = int(u32.GetWindowThreadProcessId(fg, None) or 0) if fg else 0
        cur_tid = int(k32.GetCurrentThreadId() or 0)
        attached = False
        try:
            if fg_tid and cur_tid and fg_tid != cur_tid:
                attached = bool(u32.AttachThreadInput(fg_tid, cur_tid, True))
            u32.BringWindowToTop(hwnd)
            u32.SetForegroundWindow(hwnd)
        except Exception:
            pass
        finally:
            if attached and fg_tid and cur_tid:
                try:
                    u32.AttachThreadInput(fg_tid, cur_tid, False)
                except Exception:
                    pass

    if int(u32.GetForegroundWindow() or 0) != hwnd:
        try:
            import win32com.client
            pid = _window_pid(hwnd)
            if pid:
                win32com.client.Dispatch("WScript.Shell").AppActivate(pid)
        except Exception:
            pass
    if int(u32.GetForegroundWindow() or 0) != hwnd and hasattr(u32, "SwitchToThisWindow"):
        try:
            u32.SwitchToThisWindow(hwnd, True)
        except Exception:
            pass
    if int(u32.GetForegroundWindow() or 0) != hwnd:
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message=".*coinit_flags.*", category=UserWarning)
                from pywinauto import Application
            Application(backend="uia").connect(handle=hwnd).window(handle=hwnd).set_focus()
        except Exception:
            pass

    deadline = time.monotonic() + max(0.05, wait_s)
    while time.monotonic() < deadline:
        fg_now = int(u32.GetForegroundWindow() or 0)
        if fg_now == hwnd and not u32.IsIconic(hwnd) and u32.IsWindowVisible(hwnd):
            return True, observe_window_state(hwnd), fg_now
        time.sleep(0.05)

    fg_now = int(u32.GetForegroundWindow() or 0)
    return False, observe_window_state(hwnd), fg_now


def _external_app_env() -> Dict[str, str]:
    try:
        from core.smoke_isolation import external_app_env
        return external_app_env()
    except Exception:
        return dict(os.environ)


def _launch_target(target: str, *, new_window: bool = False, url: str = "") -> Tuple[bool, str, str]:
    display, _procs, _hints, descriptor = _resolve_target_specs(target)
    key = (target or "").strip().lower()

    if key in {"chrome", "google chrome", "browser"}:
        from actions.chrome_profile import get_chrome_executable, resolve_chrome_profile
        chrome_bin = get_chrome_executable()
        if not chrome_bin:
            return False, display, "Google Chrome executable Windows par nahi mila."
        prof = resolve_chrome_profile("")
        prof_dir = prof.get("dir_name") or "Default"
        cmd = [chrome_bin, f"--profile-directory={prof_dir}"]
        if new_window:
            cmd.append("--new-window")
        if url:
            cmd.append(url)
        subprocess.Popen(cmd, shell=False, env=_external_app_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, "Google Chrome", ""

    if key in {"notepad", "note pad"}:
        subprocess.Popen(["notepad.exe"], shell=False, env=_external_app_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, "Notepad", ""

    if key in {"explorer", "file explorer", "downloads", "documents"}:
        if key in {"downloads", "documents"}:
            folder = os.path.join(os.path.expanduser("~"), "Downloads" if key == "downloads" else "Documents")
        else:
            folder = os.path.expanduser("~")
        subprocess.Popen(["explorer.exe", folder], shell=False, env=_external_app_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, "File Explorer", ""

    if key in {"calculator", "calc"}:
        os.startfile("calc.exe")
        return True, "Calculator", ""

    if descriptor:
        from actions.application_launch_executor import default_launch_executor
        started = default_launch_executor._execute_launch_strategy(descriptor, strategy_index=0)
        if not started:
            started = default_launch_executor._execute_launch_strategy(descriptor, strategy_index=1)
        if started:
            return True, descriptor.display_name, ""
        return False, descriptor.display_name, f"{descriptor.display_name} launch nahi ho paya."

    return False, display or target, f"Installed application '{target}' resolve nahi hua."


_RECENT_WINDOW_STATE: Dict[str, Any] = {
    "last_minimized_hwnd": 0,
    "last_minimized_app": "",
    "last_minimized_title": "",
    "last_opened_hwnd": 0,
    "last_opened_app": "",
}


def get_recent_window_state() -> Dict[str, Any]:
    return dict(_RECENT_WINDOW_STATE)


def control_application_window(
    action: str,
    target: str = "",
    *,
    normalized_intent: str = "WINDOW_CONTROL",
    tool_dispatched: str = "open_app",
    wait_launch_s: float = 6.0,
    url: str = "",
) -> Dict[str, Any]:
    """Unified verified Windows application & window lifecycle executor."""
    t0 = time.monotonic()
    act = (action or "OPEN").upper().strip()
    display, _procs, _hints, _desc = _resolve_target_specs(target) if target else ("Active Window", set(), [], None)

    def _finish(
        ok: bool,
        verified: bool,
        message: str,
        *,
        pid: Optional[int] = None,
        hwnd: Optional[int] = None,
        fg_hwnd: Optional[int] = None,
        state: str = "unknown",
        failure_reason: Optional[str] = None,
        failure_code: Optional[str] = None,
        identity_verified: Optional[bool] = None,
        app_label: Optional[str] = None,
    ) -> Dict[str, Any]:
        app_name = app_label or display or target or "Window"
        receipt = build_action_receipt(
            requested_action=act,
            normalized_intent=normalized_intent,
            target_application=app_name,
            tool_dispatched=tool_dispatched,
            execution_success=ok,
            verification_success=verified,
            identity_verified=identity_verified,
            target_process_id=pid,
            target_window_handle=hwnd,
            foreground_window_handle=fg_hwnd,
            observed_window_state=state,
            elapsed_ms=(time.monotonic() - t0) * 1000.0,
            failure_reason=failure_reason,
            failure_code=failure_code,
        )
        final_ok = bool(ok and verified and receipt["TARGET_IDENTITY_VERIFIED"])
        return {
            "success": final_ok,
            "verified": bool(verified and receipt["TARGET_IDENTITY_VERIFIED"]),
            "app": app_name,
            "mode": "desktop",
            "message": message,
            "receipt": receipt,
            **receipt,
        }

    if platform.system() != "Windows":
        return _finish(False, False, "Window lifecycle control requires Windows.", state="unsupported", failure_reason="unsupported_os")

    u32 = _u32()

    # SWITCH: pick another visible usable window other than current foreground
    if act == "SWITCH":
        fg = int(u32.GetForegroundWindow() or 0)
        candidates: List[int] = []

        def _enum_other(h: int, _lp: int) -> bool:
            if h != fg and u32.IsWindowVisible(h) and not u32.GetWindow(h, GW_OWNER):
                if not (_u32().GetWindowLongW(h, GWL_EXSTYLE) & WS_EX_TOOLWINDOW) and not _is_window_cloaked(h):
                    if _window_title(h) and _window_pid(h) != os.getpid():
                        candidates.append(int(h))
            return True

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
        u32.EnumWindows(WNDENUMPROC(_enum_other), 0)
        if not candidates:
            return _finish(False, False, "Switch karne ke liye koi doosri usable window nahi mili.", state="not_found", failure_reason="no_other_window")
        nxt = candidates[0]
        ok_fg, st, fg_now = activate_hwnd(nxt)
        title = _window_title(nxt) or "Window"
        if ok_fg:
            return _finish(True, True, f"{title} foreground mein le aaya.", pid=_window_pid(nxt), hwnd=nxt, fg_hwnd=fg_now, state=st, app_label=title)
        return _finish(False, False, f"{title} mila, lekin Windows ne foreground focus reject kar diya.", pid=_window_pid(nxt), hwnd=nxt, fg_hwnd=fg_now, state=st, failure_reason="focus_rejected", app_label=title)

    # Resolve target windows OR active foreground window when target is omitted ("is window ko...")
    if target and target.lower() not in {"current", "active", "active window", "this window", "window", "is window", "minimized"}:
        existing = find_usable_app_windows(target)
        # UWP apps (e.g. Calculator ApplicationFrameWindow) can take ~0.4-0.6s after launch to uncloak.
        if not existing and act in {"MINIMIZE", "MAXIMIZE", "CLOSE", "FOCUS", "ACTIVATE", "RESTORE"}:
            poll_until = time.monotonic() + 0.85
            while time.monotonic() < poll_until and not existing:
                time.sleep(0.12)
                existing = find_usable_app_windows(target)
    elif act == "RESTORE" and _RECENT_WINDOW_STATE.get("last_minimized_hwnd"):
        rec_hwnd = int(_RECENT_WINDOW_STATE["last_minimized_hwnd"])
        if rec_hwnd and u32.IsWindow(rec_hwnd):
            existing = [{
                "hwnd": rec_hwnd,
                "pid": _window_pid(rec_hwnd),
                "title": _window_title(rec_hwnd) or _RECENT_WINDOW_STATE.get("last_minimized_title") or "Window",
                "iconic": bool(u32.IsIconic(rec_hwnd)),
                "foreground": False,
            }]
        elif _RECENT_WINDOW_STATE.get("last_minimized_app"):
            existing = find_usable_app_windows(_RECENT_WINDOW_STATE["last_minimized_app"])
        else:
            existing = []
    else:
        fg = int(u32.GetForegroundWindow() or 0)
        existing = [{
            "hwnd": fg,
            "pid": _window_pid(fg),
            "title": _window_title(fg) or "Active Window",
            "iconic": bool(u32.IsIconic(fg)) if fg else False,
            "foreground": True,
        }] if fg else []

    if act == "MINIMIZE":
        visible_wins = [w for w in existing if not w.get("iconic")] or existing
        if not visible_wins:
            return _finish(False, False, f"{display} ki koi visible window nahi mili.", state="not_found", failure_reason="window_not_found", failure_code="TARGET_NOT_FOUND", identity_verified=False)
        w0 = visible_wins[0]
        hwnd, pid = w0["hwnd"], w0["pid"]
        u32.ShowWindow(hwnd, SW_MINIMIZE)
        deadline = time.monotonic() + 0.6
        while time.monotonic() < deadline:
            if u32.IsIconic(hwnd):
                _RECENT_WINDOW_STATE["last_minimized_hwnd"] = hwnd
                _RECENT_WINDOW_STATE["last_minimized_app"] = target or display
                _RECENT_WINDOW_STATE["last_minimized_title"] = w0.get("title") or display
                return _finish(True, True, f"{display} minimize kar diya.", pid=pid, hwnd=hwnd, fg_hwnd=int(u32.GetForegroundWindow() or 0), state="minimized")
            time.sleep(0.05)
        st = observe_window_state(hwnd)
        return _finish(False, False, f"{display} minimize verify nahi ho paya ({st}).", pid=pid, hwnd=hwnd, fg_hwnd=int(u32.GetForegroundWindow() or 0), state=st, failure_reason="minimize_unverified")

    if act == "MAXIMIZE":
        if not existing:
            return _finish(False, False, f"{display} ki koi window open nahi hai.", state="not_found", failure_reason="window_not_found")
        w0 = existing[0]
        hwnd, pid = w0["hwnd"], w0["pid"]
        u32.ShowWindow(hwnd, SW_SHOWMAXIMIZED)
        deadline = time.monotonic() + 0.6
        while time.monotonic() < deadline:
            if _window_placement_cmd(hwnd) == SW_SHOWMAXIMIZED:
                return _finish(True, True, f"{display} maximize kar diya.", pid=pid, hwnd=hwnd, fg_hwnd=int(u32.GetForegroundWindow() or 0), state=observe_window_state(hwnd))
            time.sleep(0.05)
        st = observe_window_state(hwnd)
        return _finish(False, False, f"{display} maximize verify nahi ho paya ({st}).", pid=pid, hwnd=hwnd, fg_hwnd=int(u32.GetForegroundWindow() or 0), state=st, failure_reason="maximize_unverified")

    if act == "CLOSE":
        if not existing:
            return _finish(False, False, f"{display} ki koi open window nahi mili.", state="not_found", failure_reason="window_not_found", failure_code="TARGET_NOT_FOUND", identity_verified=False)
        close_all_matching = (
            normalized_intent == "CLOSE_APPLICATION"
            and bool(target)
            and target.lower() not in {"current", "active", "active window", "this window", "window", "is window"}
        )
        targets_to_close = existing if close_all_matching else [existing[0]]
        primary_hwnd, primary_pid = targets_to_close[0]["hwnd"], targets_to_close[0]["pid"]
        for win_item in targets_to_close:
            try:
                u32.PostMessageW(win_item["hwnd"], WM_CLOSE, 0, 0)
            except Exception:
                pass
        deadline = time.monotonic() + (2.5 if len(targets_to_close) > 1 else 2.0)
        remaining = list(targets_to_close)
        while time.monotonic() < deadline:
            remaining = [
                w for w in targets_to_close
                if u32.IsWindow(w["hwnd"]) and u32.IsWindowVisible(w["hwnd"])
            ]
            if not remaining:
                closed_n = len(targets_to_close)
                msg = (
                    f"{display} ({closed_n} windows) safely close kar diya."
                    if closed_n > 1
                    else f"{display} close kar diya."
                )
                return _finish(True, True, msg, pid=primary_pid, hwnd=primary_hwnd, fg_hwnd=int(u32.GetForegroundWindow() or 0), state="closed", identity_verified=True)
            time.sleep(0.08)
        st = observe_window_state(remaining[0]["hwnd"])
        return _finish(
            False,
            False,
            f"{display} close nahi hua (shayad save confirmation dialog open hai ya {len(remaining)} window abhi bhi open hai).",
            pid=remaining[0]["pid"],
            hwnd=remaining[0]["hwnd"],
            fg_hwnd=int(u32.GetForegroundWindow() or 0),
            state="partially_closed" if len(remaining) < len(targets_to_close) else st,
            failure_reason="close_unverified",
            failure_code="CLOSE_CONFIRMATION_OR_STILL_OPEN",
            identity_verified=True,
        )

    if act in {"FOCUS", "ACTIVATE", "RESTORE"}:
        if not existing:
            return _finish(False, False, f"{display} ki koi open window nahi mili.", state="not_found", failure_reason="window_not_found", failure_code="TARGET_NOT_FOUND", identity_verified=False)
        target_win = next((w for w in existing if w.get("iconic")), existing[0]) if act == "RESTORE" else existing[0]
        hwnd, pid = target_win["hwnd"], target_win["pid"]
        # Verify resolved HWND matches explicit target process/title when explicit target was given
        if target and target.lower() not in {"current", "active", "active window", "this window", "window", "is window", "minimized"}:
            w_proc = str(target_win.get("process_name") or "").lower()
            w_title = str(target_win.get("title") or "").lower()
            id_ok = bool(
                (w_proc and w_proc in _procs)
                or any(h and h in w_title for h in ([display.lower()] + _hints))
            )
            if not id_ok:
                return _finish(False, False, f"{display} ki matching window confirm nahi hui.", pid=pid, hwnd=hwnd, state=observe_window_state(hwnd), failure_reason="target_identity_mismatch", failure_code="TARGET_IDENTITY_MISMATCH", identity_verified=False)
        ok_fg, st, fg_now = activate_hwnd(hwnd)
        if ok_fg:
            title_lbl = target_win.get("title") or display
            preserved_app = _RECENT_WINDOW_STATE.get("last_minimized_app") if (not target and _RECENT_WINDOW_STATE.get("last_minimized_hwnd") == hwnd) else None
            msg = f"{title_lbl} wapas foreground mein le aaya." if act == "RESTORE" else f"{title_lbl} mere saamne foreground mein le aaya."
            return _finish(True, True, msg, pid=pid, hwnd=hwnd, fg_hwnd=fg_now, state=st, identity_verified=True, app_label=preserved_app)
        return _finish(False, False, f"{display} mila hai, lekin foreground mein nahi aa paya ({st}).", pid=pid, hwnd=hwnd, fg_hwnd=fg_now, state=st, failure_reason="focus_rejected", failure_code="FOCUS_REJECTED", identity_verified=True)

    if act in {"OPEN", "OPEN_NEW_WINDOW"}:
        key_norm = (target or "").strip().lower()
        matching_existing = existing
        if key_norm in {"downloads", "documents"}:
            matching_existing = [w for w in existing if key_norm in w.get("title", "").lower()]
        pre_hwnds = {w["hwnd"] for w in existing}
        if act == "OPEN" and matching_existing and not url:
            w0 = matching_existing[0]
            hwnd, pid = w0["hwnd"], w0["pid"]
            ok_fg, st, fg_now = activate_hwnd(hwnd)
            if ok_fg:
                return _finish(True, True, f"Opened {display}.", pid=pid, hwnd=hwnd, fg_hwnd=fg_now, state=st)
            return _finish(False, False, f"{display} chal raha hai, lekin foreground mein nahi aa paya.", pid=pid, hwnd=hwnd, fg_hwnd=fg_now, state=st, failure_reason="focus_rejected")

        launched, app_label, err_msg = _launch_target(target, new_window=(act == "OPEN_NEW_WINDOW"), url=url)
        display = app_label or display
        if not launched:
            return _finish(False, False, err_msg or f"{display} open nahi ho paya.", state="not_found", failure_reason="application_not_found", failure_code="TARGET_NOT_FOUND", identity_verified=False)

        start_poll = time.monotonic()
        deadline = start_poll + max(1.0, wait_launch_s)
        extended_once = False
        retried_explorer = False
        chosen: Optional[Dict[str, Any]] = None
        while time.monotonic() < deadline or not extended_once:
            now = time.monotonic()
            if now >= deadline:
                # If the launched process (e.g. cold Win11 Store Notepad) is genuinely alive and initializing UI, extend up to 10s once.
                extended_once = True
                proc_alive = False
                if _HAS_PSUTIL and _procs:
                    try:
                        proc_alive = any(
                            (p.info.get("name") or "").lower() in _procs
                            for p in psutil.process_iter(["name"])
                        )
                    except Exception:
                        proc_alive = False
                if proc_alive and (start_poll + max(15.0, wait_launch_s)) > deadline:
                    deadline = start_poll + max(15.0, wait_launch_s)
                else:
                    break
            now_wins = find_usable_app_windows(target)
            if act == "OPEN_NEW_WINDOW":
                fresh = [w for w in now_wins if w["hwnd"] not in pre_hwnds]
                if fresh:
                    chosen = fresh[0]
                    break
            elif now_wins:
                chosen = now_wins[0]
                break
            if (not retried_explorer) and key_norm in {"explorer", "file explorer"} and (time.monotonic() - start_poll) >= 2.0:
                retried_explorer = True
                try:
                    os.startfile(os.path.expanduser("~"))
                except Exception:
                    pass
            time.sleep(0.12)

        if not chosen:
            return _finish(False, False, f"{display} open nahi ho paya. Window verify nahi hui.", state="not_found", failure_reason="window_not_verified")

        hwnd, pid = chosen["hwnd"], chosen["pid"]
        ok_fg, st, fg_now = activate_hwnd(hwnd)
        if ok_fg:
            msg = f"Opened {display} new window." if act == "OPEN_NEW_WINDOW" else f"Opened {display}."
            return _finish(True, True, msg, pid=pid, hwnd=hwnd, fg_hwnd=fg_now, state=st)
        return _finish(False, False, f"{display} start ho gaya hai, lekin foreground mein nahi aa paya.", pid=pid, hwnd=hwnd, fg_hwnd=fg_now, state=st, failure_reason="focus_rejected")

    return _finish(False, False, f"Unsupported window action '{act}'.", state="unknown", failure_reason="unsupported_action")


def _read_clipboard_text() -> Optional[str]:
    try:
        import pyperclip
        return pyperclip.paste()
    except Exception:
        return None


def _write_clipboard_text(value: str) -> bool:
    try:
        import pyperclip
        pyperclip.copy(value)
        return True
    except Exception:
        return False


def _read_notepad_editor_text(hwnd: int) -> Tuple[bool, str]:
    """Read visible active-tab editor text from Notepad via Win32 RichEditD2DPT/Edit or UIA TextPattern."""
    # 1. Fast Win32 child probe first (< 2 ms), preferring visible/active child over background tabs
    win32_found = False
    try:
        u32 = _u32()
        visible_texts: List[str] = []
        hidden_texts: List[str] = []

        def _enum_child(ch: int, _lp: int) -> bool:
            cls = _window_class(ch).lower()
            if cls in {"edit", "richeditd2dpt", "notepadtextbox"}:
                nonlocal win32_found
                win32_found = True
                ln = int(u32.SendMessageW(ch, WM_GETTEXTLENGTH, 0, 0) or 0)
                txt_val = ""
                if ln > 0:
                    buf = ctypes.create_unicode_buffer(ln + 2)
                    u32.SendMessageW(ch, WM_GETTEXT, ln + 1, buf)
                    txt_val = buf.value
                if u32.IsWindowVisible(ch):
                    visible_texts.append(txt_val)
                else:
                    hidden_texts.append(txt_val)
            return True

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
        u32.EnumChildWindows(hwnd, WNDENUMPROC(_enum_child), 0)
        if visible_texts:
            non_empty_vis = [t for t in visible_texts if t.strip()]
            return True, (non_empty_vis[0] if non_empty_vis else "")
        if hidden_texts:
            non_empty_hid = [t for t in hidden_texts if t.strip()]
            return True, (max(non_empty_hid, key=len) if non_empty_hid else "")
    except Exception:
        pass

    # 2. UIA fallback (WinUI 3 Store Notepad exposes Document TextPattern iface_text)
    def _uia_read():
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=".*coinit_flags.*", category=UserWarning)
            from pywinauto import Application
        win = Application(backend="uia").connect(handle=hwnd).window(handle=hwnd)
        for ctype in ("Document", "Edit"):
            ctrls = win.descendants(control_type=ctype, depth=6)
            # Prefer visible / non-offscreen control (active Win11 Notepad tab)
            ordered = sorted(
                ctrls,
                key=lambda ctrl: (
                    bool(getattr(ctrl, "has_keyboard_focus", lambda: False)()),
                    not bool(getattr(getattr(ctrl, "element_info", None), "is_offscreen", False)),
                ),
                reverse=True,
            )
            for c in ordered:
                try:
                    if hasattr(c, "iface_text"):
                        tval = c.iface_text.DocumentRange.GetText(-1)
                        if isinstance(tval, str) and tval:
                            return True, tval
                except Exception:
                    pass
                try:
                    txt = c.window_text()
                    if isinstance(txt, str) and txt:
                        return True, txt
                except Exception:
                    pass
                try:
                    if hasattr(c, "iface_value"):
                        val = c.iface_value.CurrentValue
                        if isinstance(val, str) and val:
                            return True, val
                except Exception:
                    pass
        for ctype in ("Document", "Edit"):
            if win.descendants(control_type=ctype, depth=6):
                return True, ""
        return None

    try:
        from actions.computer_control import _run_on_uia_thread
        uia_res = _run_on_uia_thread(_uia_read)
        if uia_res is not None:
            return uia_res
    except Exception:
        pass

    if win32_found:
        return True, ""
    return False, ""


def _focus_notepad_editor_control(hwnd: int, wait_s: float = 0.8) -> Optional[bool]:
    """Focus the visible active-tab editor control inside Windows 11 XAML or classic Notepad.

    Returns True when a live Document/Edit control accepts focus, False when controls exist
    but could not be focused cleanly, or None when UIA introspection is unavailable (e.g. mocks).
    """
    def _uia_focus():
        import warnings
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=".*coinit_flags.*", category=UserWarning)
            from pywinauto import Application
        win = Application(backend="uia").connect(handle=hwnd).window(handle=hwnd)
        candidates = []
        for ctype in ("Document", "Edit"):
            ctrls = win.descendants(control_type=ctype, depth=6)
            for c in ctrls:
                ei = getattr(c, "element_info", None)
                rect = None
                try:
                    rect = c.rectangle()
                    area = max(0, (rect.right - rect.left) * (rect.bottom - rect.top))
                except Exception:
                    area = 0
                candidates.append((
                    not bool(getattr(ei, "is_offscreen", False)),
                    area,
                    1 if ctype == "Document" else 0,
                    c,
                ))
        if not candidates:
            return None
        candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        target_ctrl = candidates[0][3]
        deadline = time.monotonic() + max(0.1, wait_s)
        while time.monotonic() < deadline:
            try:
                target_ctrl.set_focus()
            except Exception:
                pass
            try:
                if getattr(target_ctrl, "has_keyboard_focus", lambda: False)():
                    return True
            except Exception:
                pass
            time.sleep(0.08)
        return False

    try:
        from actions.computer_control import _run_on_uia_thread
        return _run_on_uia_thread(_uia_focus)
    except Exception:
        return None


def _wait_notepad_editor_ready(hwnd: int, timeout_s: float = 1.6) -> Tuple[bool, str]:
    deadline = time.monotonic() + max(0.2, timeout_s)
    while time.monotonic() < deadline:
        readable, txt = _read_notepad_editor_text(hwnd)
        if readable:
            return True, txt
        time.sleep(0.1)
    return _read_notepad_editor_text(hwnd)


def write_text_in_notepad(
    content: str,
    *,
    normalized_intent: str = "NOTEPAD_WRITE",
    preserve_existing_docs: bool = True,
    text_generated: bool = True,
) -> Dict[str, Any]:
    """
    Open/activate Notepad cleanly, preserve any non-empty user document, insert the full
    document cleanly while preserving clipboard contents, and verify visible text presence.
    """
    t0 = time.monotonic()
    text_to_write = str(content or "").strip()
    stages: Dict[str, bool] = {
        "TEXT_GENERATED": bool(text_generated and text_to_write),
        "APP_OPENED": False,
        "WINDOW_FOREGROUND_VERIFIED": False,
        "CONTENT_INSERTED": False,
        "CONTENT_VERIFIED": False,
    }
    if not text_to_write:
        receipt = build_action_receipt(
            requested_action="NOTEPAD_WRITE",
            normalized_intent=normalized_intent,
            target_application="Notepad",
            tool_dispatched="windows_system_controller",
            execution_success=False,
            verification_success=False,
            observed_window_state="unknown",
            failure_reason="empty_content",
        )
        return {"success": False, "verified": False, "stages": stages, "message": "Likhne ke liye text content empty hai.", **receipt}

    existing = find_usable_app_windows("notepad")
    if existing:
        res_open = control_application_window("FOCUS", "notepad", normalized_intent=normalized_intent, tool_dispatched="windows_system_controller")
    else:
        res_open = control_application_window("OPEN", "notepad", normalized_intent=normalized_intent, tool_dispatched="windows_system_controller", wait_launch_s=10.0)

    if not res_open.get("verified"):
        return {**res_open, "stages": stages}

    stages["APP_OPENED"] = True
    hwnd = int(res_open.get("target_window_handle") or 0)
    pid = res_open.get("target_process_id")

    # Never overwrite an existing non-empty user document
    pre_paste_text = ""
    if preserve_existing_docs and hwnd:
        readable, cur_text = _wait_notepad_editor_ready(hwnd, timeout_s=1.4)
        if readable and cur_text.strip():
            try:
                import pyautogui
                pyautogui.hotkey("ctrl", "n")
                time.sleep(0.4)
                readable2, cur_after = _read_notepad_editor_text(hwnd)
                if (not readable2) or cur_after.strip():
                    # Launch a fresh isolated Notepad window if Ctrl+N kept non-empty text
                    res_new = control_application_window("OPEN_NEW_WINDOW", "notepad", normalized_intent=normalized_intent, tool_dispatched="windows_system_controller")
                    if not res_new.get("verified"):
                        return {**res_new, "stages": stages}
                    hwnd = int(res_new.get("target_window_handle") or hwnd)
                    pid = res_new.get("target_process_id") or pid
                    _r_new, pre_paste_text = _wait_notepad_editor_ready(hwnd, timeout_s=1.6)
                else:
                    pre_paste_text = cur_after
            except Exception as exc:
                return {
                    **res_open,
                    "success": False,
                    "verified": False,
                    "stages": stages,
                    "failure_reason": f"new_document_failed:{exc}",
                    "message": "Existing Notepad document safe rakhne ke liye naya blank document nahi khul paya.",
                }
        else:
            pre_paste_text = cur_text
    else:
        _r_ready, pre_paste_text = _wait_notepad_editor_ready(hwnd, timeout_s=1.4)

    # Verify target HWND is still active right before insertion
    ok_fg, st, fg_now = activate_hwnd(hwnd)
    if not ok_fg:
        receipt = build_action_receipt(
            requested_action="NOTEPAD_WRITE",
            normalized_intent=normalized_intent,
            target_application="Notepad",
            tool_dispatched="windows_system_controller",
            execution_success=False,
            verification_success=False,
            target_process_id=pid,
            target_window_handle=hwnd,
            foreground_window_handle=fg_now,
            observed_window_state=st,
            elapsed_ms=(time.monotonic() - t0) * 1000.0,
            failure_reason="focus_rejected",
        )
        return {"success": False, "verified": False, "stages": stages, "message": "Text generate ho gaya aur Notepad open hai, lekin foreground focus na milne ke kaaran document insert nahi ho saka.", **receipt}

    stages["WINDOW_FOREGROUND_VERIFIED"] = True
    _focus_notepad_editor_control(hwnd, wait_s=0.8)
    prev_clipboard = _read_clipboard_text()
    inserted = False
    readable_after = False
    readback = ""

    def _norm_lf(s: str) -> str:
        return s.replace("\r\n", "\n").replace("\r", "\n")

    expected_norm = _norm_lf(text_to_write).strip("\n")

    def _matches_written(rb: str) -> bool:
        if not rb or not rb.strip():
            return False
        rb_lf = _norm_lf(rb).strip("\n")
        if pre_paste_text.strip() and " ".join(rb.split()) == " ".join(pre_paste_text.split()):
            return False
        if not pre_paste_text.strip():
            if rb_lf == expected_norm:
                return True
            return " ".join(rb_lf.split()) == " ".join(expected_norm.split())
        return expected_norm in rb_lf or " ".join(expected_norm.split()) in " ".join(rb_lf.split())

    try:
        if _write_clipboard_text(text_to_write):
            import pyautogui
            activate_hwnd(hwnd)
            focus_res = _focus_notepad_editor_control(hwnd, wait_s=0.8)
            if focus_res is False:
                time.sleep(0.25)
                _focus_notepad_editor_control(hwnd, wait_s=0.6)
            else:
                time.sleep(0.12)
            if int(_u32().GetForegroundWindow() or 0) == hwnd:
                pyautogui.hotkey("ctrl", "v")
                inserted = True
                # Retry readback verification ONLY; never send Ctrl+V a second time (prevents duplicate copy).
                verify_deadline = time.monotonic() + 2.0
                while time.monotonic() < verify_deadline:
                    time.sleep(0.25)
                    readable_after, readback = _read_notepad_editor_text(hwnd)
                    if readable_after and _matches_written(readback):
                        break
    finally:
        if prev_clipboard is not None:
            time.sleep(0.05)
            _write_clipboard_text(prev_clipboard)

    stages["CONTENT_INSERTED"] = bool(inserted)
    if not readable_after and not readback:
        readable_after, readback = _read_notepad_editor_text(hwnd)
    content_verified = bool(inserted and readable_after and _matches_written(readback))
    stages["CONTENT_VERIFIED"] = content_verified
    fg_after = int(_u32().GetForegroundWindow() or 0)
    st_after = observe_window_state(hwnd)
    receipt = build_action_receipt(
        requested_action="NOTEPAD_WRITE",
        normalized_intent=normalized_intent,
        target_application="Notepad",
        tool_dispatched="windows_system_controller",
        execution_success=inserted,
        verification_success=content_verified,
        identity_verified=bool(hwnd),
        target_process_id=pid,
        target_window_handle=hwnd,
        foreground_window_handle=fg_after,
        observed_window_state=st_after,
        elapsed_ms=(time.monotonic() - t0) * 1000.0,
        failure_reason=None if content_verified else "notepad_text_unverified",
        failure_code=None if content_verified else ("CONTENT_NOT_INSERTED" if not inserted else "CONTENT_UNVERIFIED"),
    )
    if content_verified:
        return {
            "success": True,
            "verified": True,
            "app": "Notepad",
            "inserted_chars": len(_norm_lf(readback).strip("\n")),
            "expected_chars": len(expected_norm),
            "stages": stages,
            "partial_completion": False,
            "message": "Notepad khol kar poora letter likh diya hai aur screen par open chhod diya hai.",
            **receipt,
        }
    actual_norm = _norm_lf(readback).strip("\n")
    return {
        "success": False,
        "verified": False,
        "app": "Notepad",
        "expected_chars": len(expected_norm),
        "actual_chars": len(actual_norm),
        "expected_preview": expected_norm[:120],
        "actual_preview": actual_norm[:120],
        "stages": stages,
        "partial_completion": bool(stages["TEXT_GENERATED"] and stages["APP_OPENED"]),
        "message": (
            f"Notepad mein text verify nahi ho paya "
            f"(expected {len(expected_norm)} chars, found {len(actual_norm)} chars)."
        ),
        **receipt,
    }
