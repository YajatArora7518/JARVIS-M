# actions/application_launch_executor.py
# Universal Application Launch Executor & Verification State Machine for JARVIS

import os
import sys
import time
import uuid
import logging
import platform
import re
import subprocess
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional, Tuple

from actions.universal_app_resolver import ApplicationDescriptor, default_app_resolver

logger = logging.getLogger("JARVIS.ApplicationLaunchExecutor")

try:
    import psutil
    _HAS_PSUTIL = True
except ImportError:
    _HAS_PSUTIL = False


@dataclass
class ActionResult:
    action_id: str
    action_type: str  # "LAUNCH_APPLICATION"
    target: str
    status: str       # "PENDING", "EXECUTING", "VERIFYING", "COMPLETED", "FAILED"
    resolved_application: Optional[str] = None
    launch_method: Optional[str] = None
    execution_started: bool = False
    verification_passed: bool = False
    verification_details: Dict[str, Any] = field(default_factory=dict)
    retry_count: int = 0
    failure_reason: Optional[str] = None
    message: str = ""


class ApplicationLaunchExecutor:
    """
    Centralized execution pipeline for launching and verifying Windows applications.
    Implements explicit state transitions: PENDING -> EXECUTING -> VERIFYING -> COMPLETED / FAILED.
    """

    def __init__(self):
        pass

    def launch_application(self, target: str, descriptor: Optional[ApplicationDescriptor] = None) -> ActionResult:
        action_id = str(uuid.uuid4())[:8]
        result = ActionResult(
            action_id=action_id,
            action_type="LAUNCH_APPLICATION",
            target=target,
            status="PENDING",
            execution_started=False,
            verification_passed=False
        )

        from core.smoke_isolation import active
        if active():
            result.status = "BLOCKED"
            return result

        print(f"[JARVIS][APP] Requested: Open {target}")
        print(f"[JARVIS][APP] Intent: LAUNCH_APPLICATION")
        print(f"[JARVIS][APP][RESOLVE] Normalized target: {target.lower()}")

        # 1. Resolve Application Descriptor if not provided
        if not descriptor:
            print(f"[JARVIS][APP][RESOLVE] Searching installed applications...")
            descriptor = default_app_resolver.resolve_application(target)

        if not descriptor:
            print(f"[JARVIS][APP][RESULT] FINAL STATUS: FAILED")
            print(f"[JARVIS][APP][RESULT] Reason: Application '{target}' not found on local system")
            result.status = "FAILED"
            result.failure_reason = "application_not_found"
            result.message = f"I couldn't find an installed application matching '{target}'."
            return result

        result.resolved_application = descriptor.display_name
        result.launch_method = descriptor.launch_type
        print(f"[JARVIS][APP][RESOLVE] Candidate found: {descriptor.display_name}")
        print(f"[JARVIS][APP][LAUNCH] Launch type: {descriptor.launch_type}")

        # STEP 0: Check if application is ALREADY RUNNING -> Focus Window
        focused = self._try_focus_existing(descriptor)
        if focused:
            print(f"[JARVIS][APP][LAUNCH] STEP 0: Focused existing running instance of {descriptor.display_name}")
            print(f"[JARVIS][APP][VERIFY] Verification started...")
            print(f"[JARVIS][APP][VERIFY] Process verified")
            print(f"[JARVIS][APP][VERIFY] Window verified")
            print(f"[JARVIS][APP][RESULT] FINAL STATUS: COMPLETED")

            result.status = "COMPLETED"
            result.execution_started = True
            result.verification_passed = True
            result.launch_method = "FOCUS_EXISTING_WINDOW"
            result.verification_details = {"mode": "focus_existing", "verified": True, "foreground_verified": True}
            result.message = f"Opened {descriptor.display_name}."
            return result

        # State transition: PENDING -> EXECUTING
        result.status = "EXECUTING"
        result.execution_started = True
        print(f"[JARVIS][APP][LAUNCH] Launching...")

        # Execute Launch with Universal Retry Strategy
        max_retries = 2
        launch_success = False

        for attempt in range(max_retries):
            result.retry_count = attempt
            launch_success = self._execute_launch_strategy(descriptor, strategy_index=attempt)
            
            # State transition: EXECUTING -> VERIFYING
            result.status = "VERIFYING"
            print(f"[JARVIS][APP][VERIFY] Verification started (Attempt {attempt + 1})...")

            ver_res = {}
            focused = False
            focus_attempts = 0
            max_checks = 100 if str(getattr(descriptor, "normalized_name", getattr(descriptor, "display_name", "")) or "").strip().casefold() == "notepad" else 40
            for check in range(max_checks):
                ver_res = self._verify_application_launched(descriptor)
                if ver_res.get('verified'):
                    w_tuple = (ver_res['hwnd'], ver_res.get('window_title', ''), ver_res.get('pid', 0)) if ver_res.get('hwnd') else None
                    focused = self._try_focus_existing(descriptor, target_window=w_tuple)
                    if focused:
                        break
                    focus_attempts += 1
                    if focus_attempts >= 2:
                        break  # A ready window with persistent OS rejected focus
                if check < max_checks - 1:
                    time.sleep(0.1)
            if ver_res.get("verified") and focused:
                ver_res["foreground_verified"] = True
                print(f"[JARVIS][APP][VERIFY] Process verified")
                print(f"[JARVIS][APP][VERIFY] Window verified")
                print(f"[JARVIS][APP][RESULT] FINAL STATUS: COMPLETED")

                result.status = "COMPLETED"
                result.verification_passed = True
                result.verification_details = ver_res
                result.message = f"Opened {descriptor.display_name}."
                return result
            elif ver_res.get("verified") and not focused:
                print(f"[JARVIS][APP][VERIFY] Verification attempt {attempt + 1} failed: Windows rejected foreground focus")
                result.status = "FAILED"
                result.verification_passed = False
                result.failure_reason = "focus_rejected"
                result.verification_details = {**ver_res, "foreground_verified": False}
                result.message = f"{descriptor.display_name} window was found, but Windows rejected foreground focus."
                return result
            else:
                print(f"[JARVIS][APP][VERIFY] Verification attempt {attempt + 1} failed: {ver_res.get('reason')}")
                if ver_res.get('startup_pending'):
                    break  # Do not launch another updater while this one is running.

        # If all retries failed verification
        print(f"[JARVIS][APP][RESULT] FINAL STATUS: FAILED")
        print(f"[JARVIS][APP][RESULT] Reason: Application launch verification failed")

        result.status = "FAILED"
        result.verification_passed = False
        result.failure_reason = "verification_failed"
        result.message = f"I tried to launch {descriptor.display_name}, but its window could not be verified."
        if ver_res.get('startup_pending'):
            result.failure_reason = 'startup_pending'
            result.verification_details = ver_res
            result.message = f'{descriptor.display_name} ki update/loading window dikhi; main app window abhi ready nahi hai.'
        return result

    def _candidate_windows(self, descriptor, include_startup=False):
        """Visible windows owned by exact application processes, excluding launchers."""
        if platform.system() != 'Windows' or not _HAS_PSUTIL:
            return []
        try:
            import win32gui
            import win32process
            names = {os.path.basename(name).casefold().removesuffix('.exe')
                     for name in (descriptor.process_names or [descriptor.display_name])}
            is_packaged = getattr(descriptor, "launch_type", "") in ["PACKAGED_APP", "SHELL_APP", "URI_APP"] or bool(getattr(descriptor, "app_user_model_id", None))
            pids = set()
            afh_pids = set()
            for proc in psutil.process_iter(['pid', 'name']):
                pname = (proc.info.get('name') or '').casefold()
                if pname.removesuffix('.exe') in names:
                    pids.add(proc.info['pid'])
                if is_packaged and pname == 'applicationframehost.exe':
                    afh_pids.add(proc.info['pid'])
            windows = []
            def collect(hwnd, _):
                try:
                    if not win32gui.IsWindowVisible(hwnd):
                        return True
                    title = win32gui.GetWindowText(hwnd).strip()
                    if not title:
                        return True
                    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                    startup = re.fullmatch(re.escape(descriptor.display_name) + r'\s+(?:updater|setup|installer|loading|splash)(?:\s*[-:].*)?', title, re.I)
                    title_match = bool(re.search(re.escape(descriptor.display_name), title, re.I)) or any(
                        bool(re.search(pat, title, re.I)) for pat in (getattr(descriptor, "window_title_patterns", None) or [])
                    )
                    owner_match = pid in pids or (pid in afh_pids and title_match)
                    if owner_match and (include_startup or not startup):
                        windows.append((hwnd, title, pid))
                except Exception:
                    pass
                return True
            if pids or afh_pids:
                try:
                    win32gui.EnumWindows(collect, None)
                except Exception as ew_err:
                    logger.debug('win32gui.EnumWindows fallback triggered: %s', ew_err)
                if not windows:
                    try:
                        import ctypes
                        import ctypes.wintypes
                        user32 = ctypes.windll.user32
                        if hasattr(user32, 'EnumWindows') and hasattr(user32, 'GetWindowThreadProcessId'):
                            WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
                            def _ctypes_collect(hwnd, _lparam):
                                try:
                                    if not user32.IsWindowVisible(hwnd):
                                        return True
                                    ln = user32.GetWindowTextLengthW(hwnd)
                                    if ln <= 0:
                                        return True
                                    buf = ctypes.create_unicode_buffer(ln + 1)
                                    user32.GetWindowTextW(hwnd, buf, ln + 1)
                                    title = buf.value.strip()
                                    if not title:
                                        return True
                                    pid_dw = ctypes.wintypes.DWORD()
                                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_dw))
                                    pid = int(pid_dw.value)
                                    startup = re.fullmatch(re.escape(descriptor.display_name) + r'\s+(?:updater|setup|installer|loading|splash)(?:\s*[-:].*)?', title, re.I)
                                    title_match = bool(re.search(re.escape(descriptor.display_name), title, re.I)) or any(
                                        bool(re.search(pat, title, re.I)) for pat in (getattr(descriptor, "window_title_patterns", None) or [])
                                    )
                                    owner_match = pid in pids or (pid in afh_pids and title_match)
                                    if owner_match and (include_startup or not startup):
                                        windows.append((hwnd, title, pid))
                                except Exception:
                                    pass
                                return True
                            user32.EnumWindows(WNDENUMPROC(_ctypes_collect), 0)
                    except Exception:
                        pass
            return windows
        except Exception as error:
            logger.debug('App window discovery failed: %s', error)
            return []

    def _try_focus_existing(self, descriptor: ApplicationDescriptor, target_window: Optional[Tuple[int, str, int]] = None) -> bool:
        """Only verify a foreground window owned by the exact app process."""
        if platform.system() != "Windows" or not _HAS_PSUTIL:
            return False
        try:
            import ctypes
            import win32gui
            import win32com.client
            user32 = ctypes.windll.user32
            kernel32 = ctypes.windll.kernel32
            candidates = [target_window] if target_window else self._candidate_windows(descriptor)[:2]
            for hwnd, title, pid in candidates:
                fg_hwnd = win32gui.GetForegroundWindow()
                attached = False
                fg_tid = 0
                cur_tid = 0
                try:
                    if hasattr(user32, 'GetWindowThreadProcessId') and hasattr(kernel32, 'GetCurrentThreadId') and fg_hwnd and fg_hwnd != hwnd:
                        fg_tid = int(user32.GetWindowThreadProcessId(fg_hwnd, None))
                        cur_tid = int(kernel32.GetCurrentThreadId())
                        if fg_tid and cur_tid and fg_tid != cur_tid and hasattr(user32, 'AttachThreadInput'):
                            attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
                    if win32gui.IsIconic(hwnd):
                        win32gui.ShowWindow(hwnd, 9)
                    if hasattr(user32, 'BringWindowToTop'):
                        user32.BringWindowToTop(hwnd)
                    win32gui.SetForegroundWindow(hwnd)
                except Exception:
                    pass
                finally:
                    if attached and fg_tid and cur_tid:
                        try:
                            user32.AttachThreadInput(fg_tid, cur_tid, False)
                        except Exception:
                            pass
                if win32gui.GetForegroundWindow() != hwnd:
                    try:
                        win32com.client.Dispatch('WScript.Shell').AppActivate(pid)
                    except Exception:
                        pass
                if win32gui.GetForegroundWindow() != hwnd and hasattr(user32, 'SwitchToThisWindow'):
                    try:
                        user32.SwitchToThisWindow(hwnd, True)
                    except Exception:
                        pass
                for _ in range(3):
                    if win32gui.GetForegroundWindow() == hwnd and not win32gui.IsIconic(hwnd):
                        return True
                    time.sleep(0.05)
        except Exception as error:
            logger.debug('App foreground verification failed: %s', error)
        return False

    def _execute_launch_strategy(self, descriptor: ApplicationDescriptor, strategy_index: int) -> bool:
        l_type = descriptor.launch_type
        exe_path = descriptor.executable_path
        app_id = descriptor.app_user_model_id
        proto = descriptor.protocol

        try:
            try:
                from core.smoke_isolation import external_app_env, active as _smoke_active
                child_env = external_app_env()
                in_smoke = bool(_smoke_active())
            except Exception:
                child_env = None
                in_smoke = False

            if strategy_index == 0:
                # Primary Strategy
                if l_type == "WIN32_EXECUTABLE" and exe_path and os.path.exists(exe_path):
                    cmd = [exe_path] + descriptor.custom_launch_args
                    subprocess.Popen(cmd, env=child_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return True

                elif l_type in ["PACKAGED_APP", "SHELL_APP"] and app_id:
                    # REQUIREMENT #1: Never blindly pass AppUserModelId to subprocess.Popen directly
                    os.startfile(f"shell:AppsFolder\\{app_id}")
                    return True

                elif l_type == "START_MENU_APP" and exe_path and os.path.exists(exe_path):
                    os.startfile(exe_path)
                    return True

                elif l_type == "URI_APP" and proto:
                    os.startfile(proto)
                    return True

                elif exe_path and os.path.exists(exe_path):
                    if in_smoke:
                        subprocess.Popen([exe_path], env=child_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        os.startfile(exe_path)
                    return True

            else:
                # Secondary Strategy (Retry fallback)
                if exe_path and os.path.exists(exe_path):
                    if in_smoke:
                        subprocess.Popen([exe_path], env=child_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        os.startfile(exe_path)
                    return True
                elif app_id:
                    subprocess.Popen(["cmd.exe", "/c", "start", f"shell:AppsFolder\\{app_id}"], env=child_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return True
                elif proto:
                    subprocess.Popen(["cmd.exe", "/c", "start", proto], env=child_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return True
        except Exception as e:
            logger.warning(f"[ApplicationLaunchExecutor] Launch strategy {strategy_index} exception: {e}")

        return False

    def _verify_application_launched(self, descriptor: ApplicationDescriptor) -> Dict[str, Any]:
        """A running process or a browser mentioning the app is not a ready app."""
        windows = self._candidate_windows(descriptor)
        if windows:
            hwnd, title, pid = windows[0]
            return {'verified': True, 'pid': pid, 'window_title': title, 'hwnd': hwnd}
        loading = bool(self._candidate_windows(descriptor, include_startup=True))
        return {'verified': False, 'startup_pending': loading,
                'reason': 'Only a startup/updater window was found.' if loading else 'No visible application-owned main window found.'}


# Singleton instance
default_launch_executor = ApplicationLaunchExecutor()
